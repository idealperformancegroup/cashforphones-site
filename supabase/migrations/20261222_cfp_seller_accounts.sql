-- Seller accounts for cashforphones.us. Everything is prefixed cfp_ because this project is shared with other apps.
create table public.cfp_sellers (
  user_id uuid primary key references auth.users(id) on delete cascade,
  name text not null check (char_length(name) between 1 and 80),
  phone text not null check (phone ~ '^[0-9]{10}$'),
  member_paid_at timestamptz, -- the one-time membership payment
  stripe_session text unique,
  created_at timestamptz not null default now()
);
-- One row. While fee_waived is on, joining is free and deals lock without a payment.
create table public.cfp_settings (id boolean primary key default true check (id), fee_waived boolean not null default false, fee_cents int not null default 399);
insert into public.cfp_settings default values;
create table public.cfp_owners (user_id uuid primary key references auth.users(id) on delete cascade);
create table public.cfp_deals (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  ref text not null check (ref ~ '^VIP-[2-9A-Z]{6}$'),
  plan text not null check (plan in ('paid','free')),
  phones jsonb not null,
  seller_gets numeric(10,2) check (seller_gets between 0 and 100000),
  carrier text check (char_length(carrier) <= 20),
  tracking text check (char_length(tracking) <= 40),
  message text check (char_length(message) <= 500), -- written by the owner, shown to the seller
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  locked_at timestamptz, signed_at timestamptz, shipped_at timestamptz, received_at timestamptz,
  approved_at timestamptz, paid_out_at timestamptz, canceled_at timestamptz,
  unique (user_id, ref)
);
create table public.cfp_signup_log (ip_hash text not null, at timestamptz not null default now());
create index cfp_signup_log_at on public.cfp_signup_log (at);

alter table public.cfp_sellers enable row level security;
alter table public.cfp_settings enable row level security;
alter table public.cfp_owners enable row level security;
alter table public.cfp_deals enable row level security;
alter table public.cfp_signup_log enable row level security;
revoke all on public.cfp_settings, public.cfp_sellers, public.cfp_owners, public.cfp_deals, public.cfp_signup_log from anon, authenticated;
grant select on public.cfp_sellers, public.cfp_deals to authenticated;
grant all on public.cfp_settings, public.cfp_sellers, public.cfp_owners, public.cfp_deals, public.cfp_signup_log to service_role;

-- A seller reads only their own rows. Nobody writes to a table directly: changes go through the functions below.
create policy "own seller row" on public.cfp_sellers for select to authenticated using (user_id = (select auth.uid()));
create policy "own deals" on public.cfp_deals for select to authenticated using (user_id = (select auth.uid()));

create function public.cfp_is_owner() returns boolean language sql stable security definer set search_path = '' as
$$ select exists (select 1 from public.cfp_owners where user_id = (select auth.uid())) $$;

-- Returns whether this deal is locked: true for a paid member or while the fee is waived. The browser can't decide that itself.
-- Only model, a short description and what the seller gets are kept. No IMEI, payout details or buyer details.
create function public.cfp_lock_in(p_ref text, p_plan text, p_phones jsonb, p_gets numeric) returns boolean
language plpgsql security definer set search_path = '' as $$
declare uid uuid := auth.uid(); clean jsonb; ok boolean;
begin
  if uid is null or not exists (select 1 from public.cfp_sellers where user_id = uid) then raise exception 'log in first' using errcode = '42501'; end if;
  if jsonb_typeof(p_phones) is distinct from 'array' or jsonb_array_length(p_phones) not between 1 and 20 then raise exception 'bad phones' using errcode = '22023'; end if;
  select jsonb_agg(jsonb_build_object('device', left(x->>'device', 60), 'details', left(coalesce(x->>'details', ''), 120)) order by n) into clean
    from jsonb_array_elements(p_phones) with ordinality t(x, n);
  if (select count(*) from public.cfp_deals where user_id = uid) >= 50 then raise exception 'too many deals' using errcode = '54000'; end if;
  select s.member_paid_at is not null or (select fee_waived from public.cfp_settings) into ok from public.cfp_sellers s where s.user_id = uid for update;
  insert into public.cfp_deals (user_id, ref, plan, phones, seller_gets, locked_at)
    values (uid, p_ref, p_plan, clean, p_gets, case when ok then now() end)
  on conflict (user_id, ref) do update
    set plan = excluded.plan, phones = excluded.phones, seller_gets = excluded.seller_gets, updated_at = now(),
        locked_at = coalesce(public.cfp_deals.locked_at, excluded.locked_at)
    where public.cfp_deals.signed_at is null and public.cfp_deals.canceled_at is null;
  return ok;
end $$;

-- The two steps a seller's own browser can report. Everything else is set by the owner.
create function public.cfp_mark(p_ref text, p_step text, p_carrier text default null, p_tracking text default null) returns void
language plpgsql security definer set search_path = '' as $$
begin
  if auth.uid() is null or p_step not in ('signed', 'shipped') then raise exception 'not allowed' using errcode = '42501'; end if;
  update public.cfp_deals set updated_at = now(),
    signed_at  = case when p_step = 'signed'  then coalesce(signed_at, now())  else signed_at end,
    shipped_at = case when p_step = 'shipped' then coalesce(shipped_at, now()) else shipped_at end,
    carrier    = case when p_step = 'shipped' then coalesce(left(p_carrier, 20), carrier)   else carrier end,
    tracking   = case when p_step = 'shipped' then coalesce(left(p_tracking, 40), tracking) else tracking end
  where user_id = auth.uid() and ref = p_ref and canceled_at is null and received_at is null;
end $$;

create function public.cfp_owner_list() returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
  if not public.cfp_is_owner() then raise exception 'not allowed' using errcode = '42501'; end if;
  return coalesce((select jsonb_agg(to_jsonb(d) || jsonb_build_object('name', s.name, 'phone', s.phone, 'member_paid_at', s.member_paid_at, 'email', u.email) order by d.updated_at desc)
    from (select * from public.cfp_deals order by updated_at desc limit 500) d
    join public.cfp_sellers s using (user_id) join auth.users u on u.id = d.user_id), '[]');
end $$;

create function public.cfp_owner_step(p_id uuid, p_step text, p_on boolean) returns void language plpgsql security definer set search_path = '' as $$
begin
  if not public.cfp_is_owner() then raise exception 'not allowed' using errcode = '42501'; end if;
  if p_step not in ('locked','signed','shipped','received','approved','paid_out','canceled') then raise exception 'bad step' using errcode = '22023'; end if;
  execute format('update public.cfp_deals set %1$I = case when $2 then coalesce(%1$I, now()) end, updated_at = now() where id = $1', p_step || '_at') using p_id, p_on;
end $$;

create function public.cfp_owner_note(p_id uuid, p_message text, p_gets numeric) returns void language plpgsql security definer set search_path = '' as $$
begin
  if not public.cfp_is_owner() then raise exception 'not allowed' using errcode = '42501'; end if;
  update public.cfp_deals set message = nullif(trim(p_message), ''), seller_gets = p_gets, updated_at = now() where id = p_id;
end $$;

-- A confirmed Stripe payment, called only by the cfp-stripe function. The payment carries the deal code; the seller becomes a paid member and their waiting deals lock.
create function public.cfp_paid(p_ref text, p_session text, p_cents int) returns text language plpgsql security definer set search_path = '' as $$
declare uid uuid;
begin
  if p_cents < (select fee_cents from public.cfp_settings) then return 'too_little'; end if;
  if exists (select 1 from public.cfp_sellers where stripe_session = p_session) then return 'already'; end if;
  select user_id into uid from public.cfp_deals where ref = p_ref order by created_at limit 1;
  if uid is null then return 'no_deal'; end if;
  update public.cfp_sellers set member_paid_at = now(), stripe_session = p_session where user_id = uid and member_paid_at is null;
  if not found then return 'already_member'; end if;
  update public.cfp_deals set locked_at = now(), updated_at = now() where user_id = uid and locked_at is null and canceled_at is null;
  return 'ok';
end $$;

-- The owner can mark a membership paid by hand, or undo it, if Stripe's notice doesn't arrive.
create function public.cfp_owner_member(p_user uuid, p_on boolean) returns void language plpgsql security definer set search_path = '' as $$
begin
  if not public.cfp_is_owner() then raise exception 'not allowed' using errcode = '42501'; end if;
  update public.cfp_sellers set member_paid_at = case when p_on then coalesce(member_paid_at, now()) end where user_id = p_user;
  if p_on then update public.cfp_deals set locked_at = now(), updated_at = now() where user_id = p_user and locked_at is null and canceled_at is null; end if;
end $$;

-- Sign-up throttle, called only by the cfp-account function: 8 an hour per address, 300 an hour in all.
create function public.cfp_signup_ok(p_ip_hash text) returns boolean language plpgsql security definer set search_path = '' as $$
begin
  perform pg_advisory_xact_lock(7241001);
  delete from public.cfp_signup_log where at < now() - interval '1 hour';
  if (select count(*) from public.cfp_signup_log where ip_hash = p_ip_hash) >= 8 or (select count(*) from public.cfp_signup_log) >= 300 then return false; end if;
  insert into public.cfp_signup_log (ip_hash) values (p_ip_hash);
  return true;
end $$;

revoke execute on function public.cfp_is_owner(), public.cfp_lock_in(text,text,jsonb,numeric), public.cfp_mark(text,text,text,text), public.cfp_owner_list(),
  public.cfp_owner_step(uuid,text,boolean), public.cfp_owner_note(uuid,text,numeric), public.cfp_owner_member(uuid,boolean), public.cfp_paid(text,text,int), public.cfp_signup_ok(text) from public, anon, authenticated;
grant execute on function public.cfp_is_owner(), public.cfp_lock_in(text,text,jsonb,numeric), public.cfp_mark(text,text,text,text), public.cfp_owner_list(),
  public.cfp_owner_step(uuid,text,boolean), public.cfp_owner_note(uuid,text,numeric), public.cfp_owner_member(uuid,boolean) to authenticated;
grant execute on function public.cfp_signup_ok(text), public.cfp_paid(text,text,int) to service_role;
