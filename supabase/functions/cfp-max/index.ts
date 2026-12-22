// Saves what the Max steps on cashforphones.us send (form-encoded, no login: the first saves happen before sign-up).
// It answers only ok or an error. When the GHL_MAX_WEBHOOK secret is set, a copy goes to GoHighLevel too.
import { createClient } from "npm:@supabase/supabase-js@2";

const ORIGINS = ["https://cashforphones.us", "https://www.cashforphones.us"];
const admin = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false, autoRefreshToken: false } });
const STEPS = ["max-quoted", "max-needs-buyer-answer", "max-no-match", "max-saw-match", "max-unlock-clicked", "max-account", "max-checkout", "max-paid", "max-go-ahead", "max-fact-sheet", "max-signed", "max-tracking"];
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/, MOST = 120_000;
const sha = async (t: string) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(t)))].map((b) => b.toString(16).padStart(2, "0")).join("");

async function save(req: Request): Promise<[number, string]> {
  if (Number(req.headers.get("content-length") ?? 0) > MOST) return [413, "too_big"];
  const text = await req.text();
  if (text.length > MOST) return [413, "too_big"];
  const pairs = [...new URLSearchParams(text)];
  if (!pairs.length || pairs.length > 80) return [400, "bad"];
  // Postgres text can't hold a zero byte
  const body: Record<string, string> = Object.fromEntries(pairs.map(([k, v]) => [k.slice(0, 60).replaceAll("\0", ""), v.replaceAll("\0", "")]));
  const news = !body.ref && body.newsletter === "yes" && /(^|,)step:newsletter(,|$)/.test(body.tags ?? "");
  if (news ? !EMAIL.test(body.email ?? "") : !/^VIP-[2-9A-Z]{6}$/.test(body.ref ?? "") || !STEPS.includes(body.progress)) return [400, "bad"];
  const ip = (req.headers.get("x-forwarded-for") ?? "").split(",")[0].trim();
  const { data, error } = await admin.rpc("cfp_save_post", { p_ref: news ? null : body.ref, p_progress: news ? "newsletter" : body.progress, p_name: body.name ?? "", p_email: body.email ?? "", p_phone: body.phone ?? "", p_body: body, p_ip_hash: await sha("cfp:" + ip) });
  if (error) throw new Error(error.message);
  if (!data) return [429, "slow_down"];
  const hook = Deno.env.get("GHL_MAX_WEBHOOK");
  if (hook) EdgeRuntime.waitUntil(fetch(hook, { method: "POST", body: new URLSearchParams(body), signal: AbortSignal.timeout(10_000) }).then((r) => { if (!r.ok) console.warn("cfp-max forward", r.status); }).catch(() => console.warn("cfp-max forward failed")));
  return [200, "ok"];
}

Deno.serve(async (req) => {
  const origin = req.headers.get("origin") ?? "";
  const headers = { "content-type": "text/plain", "cache-control": "no-store", "vary": "origin", "access-control-allow-origin": ORIGINS.includes(origin) ? origin : ORIGINS[0], "access-control-allow-credentials": "true", "access-control-allow-headers": "content-type", "access-control-allow-methods": "POST" };
  if (req.method === "OPTIONS") return new Response(null, { headers });
  let out: [number, string] = [405, "post_only"];
  try { if (req.method === "POST") out = await save(req); }
  catch (e) { console.error("cfp-max", (e as Error)?.message); out = [500, "failed"]; } // never log the body
  return new Response(out[1], { status: out[0], headers });
});
