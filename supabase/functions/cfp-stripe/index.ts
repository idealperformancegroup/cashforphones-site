// Stripe tells this function when a membership payment goes through. Stripe signs each notice, and anything without a valid signature is refused.
import Stripe from "npm:stripe@18";
import { createClient } from "npm:@supabase/supabase-js@2";

const stripe = new Stripe("sk_not_used_only_checks_signatures"); // checking a signature needs no Stripe key
const admin = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false, autoRefreshToken: false } });

Deno.serve(async (req) => {
  const secret = Deno.env.get("STRIPE_WEBHOOK_SECRET");
  if (!secret) return new Response("not set up", { status: 503 });
  let event: Stripe.Event;
  try { event = await stripe.webhooks.constructEventAsync(await req.text(), req.headers.get("stripe-signature") ?? "", secret); }
  catch { return new Response("bad signature", { status: 400 }); }
  if (event.type !== "checkout.session.completed" && event.type !== "checkout.session.async_payment_succeeded") return new Response("ignored");
  const s = event.data.object as Stripe.Checkout.Session;
  // This Stripe account may sell other things: only paid US dollar checkouts that carry one of our deal codes count
  if (s.payment_status !== "paid" || s.currency !== "usd" || !/^VIP-[2-9A-Z]{6}$/.test(s.client_reference_id ?? "")) return new Response("ignored");
  const { data, error } = await admin.rpc("cfp_paid", { p_ref: s.client_reference_id, p_session: s.id, p_cents: s.amount_total ?? 0 });
  if (error) { console.error("cfp-stripe", error.message); return new Response("try again", { status: 500 }); } // Stripe sends it again later
  if (data !== "ok") console.warn("cfp-stripe", s.id, data);
  return new Response(String(data));
});
