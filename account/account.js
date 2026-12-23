/* Seller accounts. Loaded by index.html (the "Become a member" step at lock-in) and by account/index.html (log in and deal status) and join/index.html (membership page).
   The key below is Supabase's public key. It gives access to nothing by itself: the database only shows a seller their own deals. */
(() => {
  const API = "https://ujbxgeppdjugzaetjnoj.supabase.co", KEY = "sb_publishable_2_1Vimy-g_EsCP5dpajzbA_fqR8uI_7", STORE = "cfpAccount";
  const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
  let mem = null; // used when the browser blocks storage
  const read = () => { try { return JSON.parse(localStorage.getItem(STORE)) || mem; } catch (e) { return mem; } };
  const save = s => { mem = s; try { s ? localStorage.setItem(STORE, JSON.stringify(s)) : localStorage.removeItem(STORE); } catch (e) { /* kept in memory for this visit */ } };
  const fail = (code, status) => Object.assign(new Error(code), { code, status });

  async function call(path, { method = "POST", body, token } = {}) {
    const stop = new AbortController(), t = setTimeout(() => stop.abort(), 15000);
    try {
      const headers = { apikey: KEY, "content-type": "application/json" };
      if (token) headers.authorization = `Bearer ${token}`;
      const r = await fetch(API + path, { method, headers, body: body ? JSON.stringify(body) : undefined, signal: stop.signal });
      const text = await r.text(); let data = null; try { data = text ? JSON.parse(text) : null; } catch (e) { /* not JSON */ }
      if (!r.ok) throw fail((data && (data.error_code || data.result || data.code)) || "failed", r.status);
      return data;
    } catch (e) { throw e.code && e.status ? e : fail("offline", 0); } finally { clearTimeout(t); }
  }
  const keep = d => { const s = { token: d.access_token, refresh: d.refresh_token, until: Date.now() + (d.expires_in - 60) * 1000, email: (d.user && d.user.email) || "" }; save(s); return s; };
  let renewing = null;
  async function token() {
    const s = read(); if (!s) throw fail("log_in", 401);
    if (Date.now() < s.until) return s.token;
    renewing = renewing || call("/auth/v1/token?grant_type=refresh_token", { body: { refresh_token: s.refresh } }).then(keep)
      .catch(e => { if (e.status >= 400 && e.status < 500 && e.status !== 429) { save(null); throw fail("log_in", 401); } throw e; }).finally(() => { renewing = null; });
    return (await renewing).token;
  }
  const authed = async (path, opt = {}) => {
    try { return await call(path, { ...opt, token: await token() }); }
    catch (e) { if (e.status === 401) { save(null); throw fail("log_in", 401); } throw e; }
  };
  const rpc = (name, body = {}) => authed(`/rest/v1/rpc/${name}`, { body });

  const logIn = async (email, password) => keep(await call("/auth/v1/token?grant_type=password", { body: { email: email.trim().toLowerCase(), password } }));
  const profile = async () => { const [me] = await authed("/rest/v1/cfp_sellers?select=name,phone", { method: "GET" }) || []; return me ? { ...me, email: (read() || {}).email || "" } : null; };
  // An email can have a login from another of our apps. Logging in with it here makes them a member too
  const beMember = async who => { if (!await profile()) await authed("/functions/v1/cfp-account", { body: { action: "enroll", name: who.name, phone: who.phone } }); };
  const signUp = async who => { await call("/functions/v1/cfp-account", { body: { action: "signup", ...who } }); return logIn(who.email, who.password); };
  async function logOut() { const s = read(); save(null); if (s) await call("/auth/v1/logout?scope=local", { token: s.token }).catch(() => {}); }
  async function resetPassword(hash, password) {
    const s = keep(await call("/auth/v1/verify", { body: { type: "recovery", token_hash: hash } }));
    await call("/auth/v1/user", { method: "PUT", body: { password }, token: s.token });
  }
  const say = e => ({
    invalid_credentials: "That password doesn't match this email. Try again, or text us at 225-503-2623 for a new password link.",
    exists: "This email already has a login with us. Enter its password. Forgot it? Text us at 225-503-2623, or start over with another email.",
    bad_password: "Use a password with 8 to 72 characters that isn't easy to guess.", weak_password: "Use a password with 8 to 72 characters that isn't easy to guess.",
    same_password: "Pick a password that's different from your old one.",
    bad_details: "Check your name, email and mobile number, then try again.",
    slow_down: "Too many tries from here. Wait an hour, or text us at 225-503-2623.", over_request_rate_limit: "Too many tries. Wait a few minutes, then try again.",
    otp_expired: "This link has expired or was already used. Text us at 225-503-2623 for a new one.",
    log_in: "Please log in again."
  })[e.code] || "We couldn't reach your account. Check your connection and try again, or text us at 225-503-2623.";

  /* Draws the account step inside box. onDone({ locked }) runs only once the deal is saved under the seller's account.
     locked is true when no payment is due: a member who already paid, or while the fee is waived. Otherwise send them to Stripe with the ref as client_reference_id.
     deal: { name, email, phone, ref, plan: "paid" | "free", phones: [{ device, details }], net, offer, preview, onDone }
     offer: one line about what joining costs right now. index.html owns it, so prices live in one place */
  function mount(box, deal) {
    let mode = "new", busy = false;
    const lockIn = async () => { await beMember(deal); return rpc("cfp_lock_in", { p_ref: deal.ref, p_plan: deal.plan, p_phones: deal.phones, p_gets: deal.net }); };
    const el = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };
    const s = deal.preview ? null : read(), typed = String(deal.email).trim().toLowerCase(); // someone already logged in keeps one account, even if they typed another email for this quote
    let loginEmail = typed;
    const run = async (btn, note, work) => {
      if (busy) return; busy = true; const label = btn.textContent; btn.disabled = true; btn.textContent = "One moment..."; note.hidden = true;
      try { const locked = await work(); busy = false; deal.onDone({ locked: locked === true }); }
      catch (e) {
        busy = false;
        if (e.code === "exists") { mode = "have"; return draw(say(e)); }
        if (e.code === "log_in") { if (mode === "in") loginEmail = s.email; mode = "have"; return draw(say(e)); }
        note.textContent = say(e); note.hidden = false;
      }
      finally { btn.disabled = false; btn.textContent = label; }
    };
    function draw(message) {
      const form = el("form", { className: "lock", noValidate: true }), note = el("p", { className: "mx-note full", hidden: !message, textContent: message || "" });
      note.setAttribute("role", "alert");
      const btn = el("button", { className: "btn btn-primary lock-btn", type: "submit" }), bar = el("div", { className: "submit-bar full" }, btn);
      if (mode === "in") {
        btn.textContent = "Lock in this deal";
        form.append(el("p", { className: "hint full", textContent: `You're logged in as ${s.email}. This deal goes in that account.` }), note, bar);
        if (s.email !== typed) { const other = el("button", { type: "button", className: "btn btn-ghost", textContent: "Use a different account" }); other.onclick = () => { mode = "new"; draw(); }; bar.append(other); }
        form.onsubmit = e => { e.preventDefault(); run(btn, note, lockIn); };
        return box.replaceChildren(form);
      }
      const fresh = mode === "new", input = el("input", { type: "password", required: true, placeholder: " ", autocomplete: fresh ? "new-password" : "current-password", maxLength: 72 });
      const user = el("input", { type: "email", autocomplete: "username", inputMode: "email", placeholder: " ", maxLength: 200, value: fresh ? typed : loginEmail, readOnly: fresh, hidden: fresh }); // hidden for a new member, so the phone can save the login
      const who = fresh ? user : el("label", { className: "fld full is-filled" }, user, el("span", { textContent: "Your member email" }), el("small", { className: "fld-err", textContent: "Enter a valid email address." }));
      if (!fresh) user.oninput = () => { loginEmail = user.value; who.classList.toggle("is-filled", !!user.value); who.classList.remove("is-invalid"); };
      const fld = el("label", { className: "fld full" }, input, el("span", { textContent: fresh ? "Make a password (8 or more characters)" : "Your password" }), el("small", { className: "fld-err", textContent: fresh ? "Use at least 8 characters." : "Enter your password." }));
      input.oninput = () => { fld.classList.toggle("is-filled", !!input.value); fld.classList.remove("is-invalid"); };
      btn.textContent = fresh ? "Become a member and continue" : "Log in and continue";
      const swap = el("button", { type: "button", className: "btn btn-ghost", textContent: fresh ? "I'm already a member" : "I'm new here" });
      swap.onclick = () => { mode = fresh ? "have" : "new"; draw(); };
      bar.append(swap, el("p", { className: "fineprint", textContent: fresh ? "We save your name, email, mobile number and this deal, so you can log in and check its status." : "Forgot your password? Text us at 225-503-2623." }));
      form.append(el("p", { className: "hint full", textContent: "Members can log in anytime to see where their deal stands." + (fresh ? ` Your login is ${typed}.` : "") }), fresh && deal.offer ? el("p", { className: "mx-note full", textContent: deal.offer }) : "", note, who, fld, bar);
      form.onsubmit = e => {
        e.preventDefault(); const p = input.value;
        if (!fresh && !EMAIL.test(user.value.trim())) { who.classList.add("is-invalid"); return user.focus(); }
        if (fresh ? p.length < 8 : !p) { fld.classList.add("is-invalid"); return input.focus(); }
        if (deal.preview) return deal.onDone({ locked: deal.plan === "free" }); // preview saves nothing
        run(btn, note, async () => { await (fresh ? signUp({ name: deal.name, email: deal.email, phone: deal.phone, password: p }) : logIn(user.value, p)); return lockIn(); });
      };
      box.replaceChildren(form);
    }
    if (s) mode = "in";
    draw();
  }

  /* A step the seller finished on the site. Quietly does nothing when they aren't logged in, so it can never block the sale */
  const mark = (ref, step, t = {}) => read() ? rpc("cfp_mark", { p_ref: ref, p_step: step, p_carrier: t.carrier || null, p_tracking: t.tracking || null }).catch(() => {}) : Promise.resolve();

  // Where to ship, only once this member's deal is locked and signed. Empty until the owner fills it in
  const shipTo = ref => rpc("cfp_ship_to", { p_ref: ref });
  const track = (ref, carrier, number) => rpc("cfp_mark", { p_ref: ref, p_step: "shipped", p_carrier: carrier, p_tracking: number });

  // Joining without a deal, from join/index.html. direct tells the server to list them for the owner
  const join = who => signUp({ ...who, direct: true });

  window.CFPAccount = { mount, mark, shipTo, track, join, beMember, profile, logIn, logOut, resetPassword, say, EMAIL, loggedIn: () => !!read(), email: () => (read() || {}).email || "",
    deals: () => authed("/rest/v1/cfp_deals?select=ref,plan,phones,seller_gets,carrier,tracking,message,created_at,locked_at,signed_at,shipped_at,received_at,approved_at,paid_out_at,canceled_at&order=created_at.desc", { method: "GET" }),
    owner: { leads: () => rpc("cfp_owner_leads"), posts: key => rpc("cfp_owner_posts", { p_key: key }), settings: () => rpc("cfp_owner_settings"), saveSettings: (shipTo, waived) => rpc("cfp_owner_save_settings", { p_ship_to: shipTo, p_fee_waived: waived }), is: () => rpc("cfp_is_owner"), list: () => rpc("cfp_owner_list"), step: (id, step, on) => rpc("cfp_owner_step", { p_id: id, p_step: step, p_on: on }), member: (user, on) => rpc("cfp_owner_member", { p_user: user, p_on: on }), note: (id, message, gets) => rpc("cfp_owner_note", { p_id: id, p_message: message, p_gets: gets }), passwordLink: id => authed("/functions/v1/cfp-account", { body: { action: "password_link", user_id: id } }) } };
})();
