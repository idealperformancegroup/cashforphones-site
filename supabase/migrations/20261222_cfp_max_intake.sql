-- Launch free: joining costs nothing while fee_waived is on. Whoever joins then stays a member (member_since), also after the fee starts.
alter table public.cfp_sellers add column member_since timestamptz;
alter table public.cfp_settings add column ship_to text check (char_length(ship_to) <= 400); -- where sellers ship; shown only after they sign. Never a buyer's name
alter table public.cfp_settings alter column fee_cents set default 4999;
update public.cfp_settings set fee_waived = true, fee_cents = 4999; -- $49.99 from January 1, 2027, free for whoever joins before then

-- Everything the Max steps on the site send, as sent. It holds IMEIs, payout choice and signed text, so only an owner can read it.
create table public.cfp_max_posts (
  id bigint generated always as identity primary key,
  at timestamptz not null default now(),
  ref text check (ref ~ '^VIP-[2-9A-Z]{6}$'),
  progress text not null check (progress ~ '^[a-z-]{3,40}$'),
  name text, email text, phone text,
  body jsonb not null check (pg_column_size(body) <= 200000),
  ip_hash text not null
);
create index cfp_max_posts_ref on public.cfp_max_posts (ref, id);
create index cfp_max_posts_at on public.cfp_max_posts (at);
alter table public.cfp_max_posts enable row level security;
revoke all on public.cfp_max_posts from anon, authenticated;
grant all on public.cfp_max_posts to service_role;

-- Called only by the cfp-max function. 150 saves an hour per address, 3000 in all.
create function public.cfp_save_post(p_ref text, p_progress text, p_name text, p_email text, p_phone text, p_body jsonb, p_ip_hash text) returns boolean
language plpgsql security definer set search_path = '' as $$
begin
  if (select count(*) from public.cfp_max_posts where at > now() - interval '1 hour' and ip_hash = p_ip_hash) >= 150
    or (select count(*) from public.cfp_max_posts where at > now() - interval '1 hour') >= 3000 then return false; end if;
  insert into public.cfp_max_posts (ref, progress, name, email, phone, body, ip_hash) values (p_ref, p_progress, left(p_name, 120), left(p_email, 200), left(p_phone, 40), p_body, p_ip_hash);
  return true;
end $$;

create or replace function public.cfp_lock_in(p_ref text, p_plan text, p_phones jsonb, p_gets numeric) returns boolean
language plpgsql security definer set search_path = '' as $$
declare uid uuid := auth.uid(); clean jsonb; ok boolean;
begin
  if uid is null or not exists (select 1 from public.cfp_sellers where user_id = uid) then raise exception 'log in first' using errcode = '42501'; end if;
  if jsonb_typeof(p_phones) is distinct from 'array' or jsonb_array_length(p_phones) not between 1 and 20 then raise exception 'bad phones' using errcode = '22023'; end if;
  select jsonb_agg(jsonb_build_object('device', left(x->>'device', 60), 'details', left(coalesce(x->>'details', ''), 120)) order by n) into clean
    from jsonb_array_elements(p_phones) with ordinality t(x, n);
  if (select count(*) from public.cfp_deals where user_id = uid) >= 50 then raise exception 'too many deals' using errcode = '54000'; end if;
  select s.member_paid_at is not null or s.member_since is not null or (select fee_waived from public.cfp_settings) into ok from public.cfp_sellers s where s.user_id = uid for update;
  if ok then update public.cfp_sellers set member_since = coalesce(member_since, now()) where user_id = uid; end if;
  insert into public.cfp_deals (user_id, ref, plan, phones, seller_gets, locked_at)
    values (uid, p_ref, p_plan, clean, p_gets, case when ok then now() end)
  on conflict (user_id, ref) do update
    set plan = excluded.plan, phones = excluded.phones, seller_gets = excluded.seller_gets, updated_at = now(),
        locked_at = coalesce(public.cfp_deals.locked_at, excluded.locked_at)
    where public.cfp_deals.signed_at is null and public.cfp_deals.canceled_at is null;
  return ok;
end $$;

-- The shipping address, only for a member with a locked and signed deal
create function public.cfp_ship_to(p_ref text) returns text language sql stable security definer set search_path = '' as $$
  select s.ship_to from public.cfp_settings s where exists (select 1 from public.cfp_deals d where d.user_id = (select auth.uid()) and d.ref = p_ref
    and d.locked_at is not null and d.signed_at is not null and d.canceled_at is null)
$$;

-- One line per seller, newest first, with everyone who stopped before signing up
create function public.cfp_owner_leads() returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
  if not public.cfp_is_owner() then raise exception 'not allowed' using errcode = '42501'; end if;
  return coalesce((select jsonb_agg(to_jsonb(g) order by g.last_at desc) from (
    select coalesce(ref, lower(email)) as key, ref, max(at) as last_at, min(at) as first_at, (array_agg(progress order by id desc))[1] as progress,
      (array_agg(name order by id desc) filter (where name <> ''))[1] as name, (array_agg(email order by id desc) filter (where email <> ''))[1] as email,
      (array_agg(phone order by id desc) filter (where phone <> ''))[1] as phone, (array_agg(body->>'device' order by id desc) filter (where body->>'device' <> ''))[1] as device
    from public.cfp_max_posts group by coalesce(ref, lower(email)), ref order by max(id) desc limit 300) g), '[]');
end $$;

create function public.cfp_owner_posts(p_key text) returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
  if not public.cfp_is_owner() then raise exception 'not allowed' using errcode = '42501'; end if;
  return coalesce((select jsonb_agg(jsonb_build_object('at', at, 'progress', progress, 'body', body) order by id desc)
    from (select * from public.cfp_max_posts where coalesce(ref, lower(email)) = p_key order by id desc limit 40) x), '[]');
end $$;

create function public.cfp_owner_settings() returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
  if not public.cfp_is_owner() then raise exception 'not allowed' using errcode = '42501'; end if;
  return (select jsonb_build_object('ship_to', ship_to, 'fee_waived', fee_waived) from public.cfp_settings);
end $$;
create function public.cfp_owner_save_settings(p_ship_to text, p_fee_waived boolean) returns void language plpgsql security definer set search_path = '' as $$
begin
  if not public.cfp_is_owner() then raise exception 'not allowed' using errcode = '42501'; end if;
  update public.cfp_settings set ship_to = nullif(trim(p_ship_to), ''), fee_waived = p_fee_waived where id;
end $$;

revoke execute on function public.cfp_save_post(text,text,text,text,text,jsonb,text), public.cfp_ship_to(text), public.cfp_owner_leads(), public.cfp_owner_posts(text),
  public.cfp_owner_settings(), public.cfp_owner_save_settings(text,boolean) from public, anon, authenticated;
grant execute on function public.cfp_ship_to(text), public.cfp_owner_leads(), public.cfp_owner_posts(text), public.cfp_owner_settings(), public.cfp_owner_save_settings(text,boolean) to authenticated;
grant execute on function public.cfp_save_post(text,text,text,text,text,jsonb,text) to service_role;
