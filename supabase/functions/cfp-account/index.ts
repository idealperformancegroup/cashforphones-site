// Sign-up and password links for seller accounts on cashforphones.us. Logging in goes straight to Supabase Auth.
import { createClient } from "npm:@supabase/supabase-js@2";

const ORIGINS = ["https://cashforphones.us", "https://www.cashforphones.us"];
const admin = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false, autoRefreshToken: false } });
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

const sha = async (t: string) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(t)))].map((b) => b.toString(16).padStart(2, "0")).join("");

async function signUp(req: Request, b: Record<string, unknown>) {
  const email = String(b.email ?? "").trim().toLowerCase(), password = String(b.password ?? "");
  const name = String(b.name ?? "").trim().slice(0, 80), phone = String(b.phone ?? "").replace(/\D/g, "").replace(/^1(?=\d{10}$)/, "");
  if (!EMAIL.test(email) || email.length > 200 || !name || !/^\d{10}$/.test(phone)) return [400, "bad_details"];
  if (password.length < 8 || password.length > 72) return [400, "bad_password"];
  const ip = (req.headers.get("x-forwarded-for") ?? "").split(",")[0].trim();
  const { data: ok, error: limitError } = await admin.rpc("cfp_signup_ok", { p_ip_hash: await sha("cfp:" + ip) });
  if (limitError) throw limitError;
  if (!ok) return [429, "slow_down"];
  const addSeller = async (id: string) => {
    // Whoever joins while the fee is waived stays a member, even if their first deal comes after it starts
    const { data: set, error } = await admin.from("cfp_settings").select("fee_waived").single();
    if (error) return error;
    return (await admin.from("cfp_sellers").insert({ user_id: id, name, phone, member_since: set.fee_waived ? new Date().toISOString() : null })).error;
  };
  // The email isn't proven to be theirs. That's safe because a deal belongs to the login that made it, never to whoever types the same email.
  const { data, error } = await admin.auth.admin.createUser({ email, password, email_confirm: true, app_metadata: { app: "cfp" } });
  if (error) {
    if (error.code === "email_exists") return [409, "exists"]; // may be a login from another app in this shared project: see enroll
    if (error.code === "weak_password") return [400, "bad_password"];
    throw error;
  }
  const rowError = await addSeller(data.user.id);
  if (rowError) { await admin.auth.admin.deleteUser(data.user.id); throw rowError; }
  // Joined from the join page, with no quote: put them on the owner's People page. A miss here never undoes the sign-up
  if (b.direct === true) {
    const { data: saved, error: listError } = await admin.rpc("cfp_save_post", { p_ref: null, p_progress: "joined", p_name: name, p_email: email, p_phone: phone, p_body: { name, email, phone, member_emails: "yes", source: "join page" }, p_ip_hash: await sha("cfp:" + ip) });
    if (listError || !saved) console.warn("cfp-account: joined, but not listed", listError?.message ?? "limit");
  }
  return [200, "ok"];
}

// This Supabase project is shared, so an email can already have a login from another app. Once they log in with it, this makes them a member too.
async function enroll(req: Request, b: Record<string, unknown>) {
  const { data: me } = await admin.auth.getUser((req.headers.get("authorization") ?? "").replace(/^Bearer /i, ""));
  if (!me?.user) return [401, "log_in"];
  const name = String(b.name ?? "").trim().slice(0, 80), phone = String(b.phone ?? "").replace(/\D/g, "").replace(/^1(?=\d{10}$)/, "");
  if (!name || !/^\d{10}$/.test(phone)) return [400, "bad_details"];
  const { data: set, error: setError } = await admin.from("cfp_settings").select("fee_waived").single();
  if (setError) throw setError;
  const { error } = await admin.from("cfp_sellers").upsert({ user_id: me.user.id, name, phone, member_since: set.fee_waived ? new Date().toISOString() : null }, { onConflict: "user_id", ignoreDuplicates: true });
  if (error) throw error;
  return [200, "ok"];
}

// The owner makes a one-time link and texts it to the number on file. Only for seller accounts, never for an owner.
async function passwordLink(req: Request, b: Record<string, unknown>) {
  const { data: me } = await admin.auth.getUser((req.headers.get("authorization") ?? "").replace(/^Bearer /i, ""));
  if (!me?.user) return [401, "log_in"];
  const isOwner = async (id: string) => { const { data, error } = await admin.from("cfp_owners").select("user_id").eq("user_id", id).maybeSingle(); if (error) throw error; return !!data; };
  if (!await isOwner(me.user.id)) return [403, "not_allowed"];
  const id = String(b.user_id ?? "");
  const { data: seller } = await admin.from("cfp_sellers").select("user_id").eq("user_id", id).maybeSingle();
  if (!seller || await isOwner(id)) return [404, "not_found"];
  const { data: u } = await admin.auth.admin.getUserById(id);
  if (!u?.user?.email) return [404, "not_found"];
  const { data, error } = await admin.auth.admin.generateLink({ type: "recovery", email: u.user.email });
  if (error) throw error;
  return [200, "ok", { link: `https://cashforphones.us/account/#reset=${data.properties.hashed_token}` }];
}

Deno.serve(async (req) => {
  const origin = req.headers.get("origin") ?? "";
  const headers = { "content-type": "application/json", "cache-control": "no-store", "vary": "origin", "access-control-allow-origin": ORIGINS.includes(origin) ? origin : ORIGINS[0], "access-control-allow-headers": "authorization, apikey, content-type", "access-control-allow-methods": "POST" };
  if (req.method === "OPTIONS") return new Response(null, { headers });
  let out: unknown[] = [405, "post_only"];
  try {
    if (req.method === "POST") {
      const b = await req.json().catch(() => ({}));
      out = b.action === "signup" ? await signUp(req, b) : b.action === "enroll" ? await enroll(req, b) : b.action === "password_link" ? await passwordLink(req, b) : [400, "bad_action"];
    }
  } catch (e) {
    console.error("cfp-account", (e as Error)?.message ?? e); // never log the request: it holds a password
    out = [500, "failed"];
  }
  return new Response(JSON.stringify({ result: out[1], ...(out[2] as object ?? {}) }), { status: out[0] as number, headers });
});
