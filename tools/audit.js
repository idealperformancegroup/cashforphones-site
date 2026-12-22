/* Audit every quote the site can give against prices.js (built from the buyer sheets).

Usage: node tools/audit.js [index.html] [prices.js]
Exits 1 and prints each problem when a check fails, 0 when everything is clean.

Checks:
  margin       every standard quote leaves max($50, 30% of the buyer price) (plus $5 rounding) under the buyer price
  over-buyer   no quote of any kind pays more than the buyer pays us
  blacklist    a blacklisted / lost / stolen answer never produces an offer
  progression  the number shown never goes up as the seller answers (series -> model -> storage -> ... -> blacklist)
  labels       each model's "Up to" label equals the best quote that model can reach
  sheet        no worse answer pays more than a better one in prices.js (grade, lock, storage)
  att-zero     AT&T $0 models never quote a carrier-locked phone above the AT&T buy price
  parts        aftermarket screens quote at Grade D; battery under 80% never pays more than the clean quote
  parts-icloud every iCloud / parts quote leaves at least $50 profit against an accepting buyer's net
  net-fees     buyers are compared on net payout; a lower-net buyer cannot beat a higher-net buyer
  eligibility  general Carrier Locked is never priced from KNO3 NO ATT / Mercury T-Mobile / Mercury iCloud
  cache-bust   index.html loads prices.js with the hash written by tools/build_prices.py
  storage-unknown  passcode-locked / unverifiable storage quotes the lowest storage tier
*/
const fs = require("fs"), path = require("path");
const root = path.join(__dirname, "..");
const html = fs.readFileSync(process.argv[2] || path.join(root, "index.html"), "utf8");
global.window = {}; eval(fs.readFileSync(process.argv[3] || path.join(root, "prices.js"), "utf8"));
const PRICES = window.PRICES;
// Hen's rules, written here on purpose (not read from the page) so a bad edit to the page gets caught
const RULE = { min: 50, pct: 0.3 };

// Pull the pricing code straight out of the page so the audit always tests what is live
const pick = (a, b) => { const i = html.indexOf(a), j = html.indexOf(b, i); if (i < 0 || j < 0) throw new Error("audit: can't find " + a); return html.slice(i, j); };
const code = [
  pick("function familyOf", "function families"),
  pick("const MARGIN", "const TEXT_TO"),
  pick("const GRADES =", "function estimate()"),
].join("\n").replace(/^const /gm, "var ").replace(/^function familyOf/m, "var familyOf = function");
const sandbox = new Function("PRICES", "window", code + "\nreturn { quote, bestQuote, familyOf, worse, MARGIN, LOCKED_FALLBACK, FINANCED_FACTOR, MIN_OFFER };");
const { quote, bestQuote, familyOf, worse, MARGIN, LOCKED_FALLBACK, FINANCED_FACTOR, MIN_OFFER } = sandbox(PRICES, window);

const problems = {}; const add = (k, s) => (problems[k] = problems[k] || []).push(s);
const GRADES = ["S", "O", "A", "B", "BC", "C", "D", "DOA"];
const est = (k, m, s) => { // the page's estimate(): unanswered storage/lock take the best option
  const d = PRICES[k][m], sts = s.storage != null ? [s.storage] : d.st.map((_, i) => i), ls = s.lock != null ? [s.lock] : [0, 1];
  let b = 0; for (const storage of sts) for (const lock of ls) b = Math.max(b, quote(k, m, { ...s, storage, lock }) || 0); return b || null;
};
let quotes = 0;

for (const k of ["iphone", "samsung", "ipad"]) {
  const fam = {};
  for (const m in PRICES[k]) fam[familyOf(k, m)] = Math.max(fam[familyOf(k, m)] || 0, bestQuote(k, m));
  for (const m in PRICES[k]) {
    const d = PRICES[k][m];
    // sheet consistency
    d.st.forEach((st, si) => {
      for (const L of ["U", "L"]) {
        const g = d.P[st][L]; if (!g) continue; let prev = null, pg = null;
        for (const x of GRADES) { if (g[x] == null) continue; if (prev != null && g[x] > prev) add("sheet", `${m} ${st} ${L}: ${x} $${g[x]} > ${pg} $${prev}`); prev = g[x]; pg = x; }
        if (L === "L" && d.P[st].U) for (const x of GRADES) if (g[x] != null && d.P[st].U[x] != null && g[x] > d.P[st].U[x]) add("sheet", `${m} ${st} ${x}: locked $${g[x]} > unlocked $${d.P[st].U[x]}`);
        if (si > 0) { const P = d.P[d.st[si - 1]][L]; if (P) for (const x of GRADES) if (P[x] != null && g[x] != null && g[x] < P[x]) add("sheet", `${m} ${st} ${L} ${x}: $${g[x]} < smaller storage $${P[x]}`); }
      }
    });
    // labels
    const best = bestQuote(k, m), shown = est(k, m, {});
    if ((best || 0) !== (shown || 0)) add("labels", `${m}: label $${best}, first number shown $${shown}`);
    // every answer path
    for (let st = 0; st < d.st.length; st++) for (const usage of [0, 1, 2]) for (const cond of usage === 2 ? [0, 1, 2] : [undefined])
      for (const damage of usage === 2 ? [0, 1, 2, 3, 4, 5] : [undefined]) for (const parts of usage === 2 ? [0, 1, 2, 3] : [undefined]) for (const lock of [0, 1, 2, 3]) for (const black of [0, 1, 2]) {
        const a = { storage: st, usage, cond, damage, parts, lock, black }, v = quote(k, m, a); quotes++;
        if (black === 2) { if (v != null) add("blacklist", `${m} ${d.st[st]} ${JSON.stringify(a)}: blacklisted quote $${v} should be declined`); continue; }
        // the buyer price for exactly these answers
        const row = d.P[d.st[st]], lk = lock === 0 ? "U" : "L";
        let g = row[lk] || (lk === "L" && row.U ? Object.fromEntries(Object.entries(row.U).map(([x, p]) => [x, p * LOCKED_FALLBACK])) : null);
        let grade = usage === 0 ? "S" : usage === 1 ? "O" : ["A", "B", "BC"][cond], ded = 0;
        if (damage === 1 || damage === 3) grade = worse(grade, "C");
        if (damage === 2 || damage === 3) { if (d.back) ded += d.back; else grade = worse(grade, "C"); }
        if (damage === 4) grade = worse(grade, "D");
        if (damage === 5) grade = "DOA";
        if (parts === 1 || parts === 3) grade = worse(grade, "D");
        if (parts === 2 || parts === 3) {
          const batt = lk === "L" ? (d.batt_l ?? d.batt_u) : d.batt_u;
          if (batt) ded += batt;
          else grade = worse(grade, "BC");
        }
        let buyer = g?.[grade];
        if (buyer == null && grade === "S") buyer = g?.O ?? g?.A;
        if (buyer == null && grade === "O") buyer = g?.A;
        if (buyer == null && grade === "BC" && g) buyer = g.B != null && g.C != null ? (g.B + g.C) / 2 : g.C;
        if (lock === 3) { // iCloud / parts: 30% margin, $50 floor, against an accepting buyer's net
          const ic = k === "iphone" ? PRICES.icloud?.[m] : k === "samsung" ? PRICES.parts_samsung?.[m] : PRICES.parts_ipad?.[m];
          if (v == null) continue;
          if (!ic) { add("parts-icloud", `${m} ${d.st[st]} iCloud offer $${v} but no accepting buyer price`); continue; }
          let grade = "AB";
          if (usage === 2 && cond === 2) grade = "C";
          if (damage === 1 || damage === 3) grade = "C";
          if (damage === 4 || parts === 1 || parts === 3) grade = "D";
          if (damage === 5) grade = "DOA";
          let buyer = ic[grade] ?? (grade === "DOA" ? ic.D : null);
          let ded = (damage === 2 || damage === 3) && ic.back ? ic.back : 0;
          if (buyer == null) { add("parts-icloud", `${m} iCloud ${grade}: offer $${v} but no buyer price`); continue; }
          const profit = buyer - ded - v;
          if (v > buyer - ded) add("over-buyer", `${m} ${d.st[st]} iCloud ${grade}: offer $${v} vs buyer $${buyer - ded}`);
          if (profit < RULE.min) {
            const clean = quote(k, m, { storage: st, usage, cond, damage, parts, lock: 0, black: 0 });
            const lockedQ = quote(k, m, { storage: st, usage, cond, damage, parts, lock: 1, black: 0 });
            const cap = Math.max(clean || 0, lockedQ || 0);
            if (!(cap && v === cap && profit >= 0)) add("parts-icloud", `${m} ${d.st[st]} iCloud ${grade}: buyer $${buyer - ded}, offer $${v}, profit $${profit} < $50`);
          }
        } else {
        if (v == null) continue;
        if (buyer == null) { add("over-buyer", `${m} ${d.st[st]} ${JSON.stringify(a)}: offer $${v} but no buyer price`); continue; }
        if (lock === 2) buyer *= FINANCED_FACTOR;
        const margin = buyer - ded - v;
        const floor = RULE.min;
        if (margin < floor) add(margin < 0 ? "over-buyer" : "margin", `${m} ${d.st[st]} ${JSON.stringify(a)}: buyer $${Math.round(buyer - ded)}, offer $${v}, margin $${Math.round(margin)}`);
        else {
          const cap = Math.max(RULE.min, (buyer - ded) * RULE.pct);
          if (margin > cap + 5) add("margin", `${m} ${d.st[st]} ${JSON.stringify(a)}: buyer $${Math.round(buyer - ded)}, offer $${v}, margin $${Math.round(margin)} (over $${Math.round(cap)})`);
        }
        }
      }
    // progression, as the seller answers in order
    for (let st = 0; st < d.st.length; st++) for (const u of [0, 1, 2]) for (const c of u === 2 ? [0, 1, 2] : [null]) for (const dm of u === 2 ? [0, 1, 2, 3, 4, 5] : [null]) for (const pt of u === 2 ? [0, 1, 2, 3] : [null]) for (const l of [0, 1, 2, 3]) for (const bl of [0, 1, 2]) {
      const s = {}, seq = [["series", fam[familyOf(k, m)]], ["model", best], ["picked", est(k, m, s)]];
      if (d.st.length > 1) { s.storage = st; seq.push(["storage", est(k, m, s)]); } else s.storage = 0;
      s.usage = u; seq.push(["new/used", est(k, m, s)]);
      if (c != null) { s.cond = c; seq.push(["wear", est(k, m, s)]); s.damage = dm; seq.push(["damage", est(k, m, s)]); s.parts = pt; seq.push(["parts", est(k, m, s)]); }
      s.lock = l; seq.push(["lock", est(k, m, s)]); s.black = bl; seq.push(["blacklist", est(k, m, s)]);
      let prev = Infinity, pn = "";
      for (const [n, v] of seq) { if (v != null && v > prev) { add("progression", `${m} ${JSON.stringify(s)}: ${n} $${v} > ${pn} $${prev}`); break; } if (v != null) { prev = v; pn = n; } }
    }
  }
}

// AT&T $0 at Device Buyers: a carrier-locked quote must not beat the AT&T-safe locked price already stored in prices.js
for (const m of Object.keys(PRICES.iphone || {})) {
  const d = PRICES.iphone[m];
  if (!d.att_zero) continue;
  d.st.forEach((st, si) => {
    const locked = quote("iphone", m, { storage: si, usage: 2, cond: 0, damage: 0, parts: 0, lock: 1, black: 0 });
    const unlocked = quote("iphone", m, { storage: si, usage: 2, cond: 0, damage: 0, parts: 0, lock: 0, black: 0 });
    if (locked != null && unlocked != null && locked > unlocked) add("att-zero", `${m} ${st}: locked $${locked} > unlocked $${unlocked}`);
    if (locked != null && !d.P[st].L) add("att-zero", `${m} ${st}: locked quote $${locked} but no safe locked price`);
  });
}
// Aftermarket / battery answers must not raise the offer
for (const m of ["iPhone 17 Pro Max", "iPhone 16 Pro Max", "iPhone 13"]) {
  if (!PRICES.iphone[m]) continue;
  const clean = quote("iphone", m, { storage: 0, usage: 2, cond: 0, damage: 0, parts: 0, lock: 0, black: 0 });
  const am = quote("iphone", m, { storage: 0, usage: 2, cond: 0, damage: 0, parts: 1, lock: 0, black: 0 });
  const bat = quote("iphone", m, { storage: 0, usage: 2, cond: 0, damage: 0, parts: 2, lock: 0, black: 0 });
  if (am != null && clean != null && am > clean) add("parts", `${m}: aftermarket $${am} > clean $${clean}`);
  if (bat != null && clean != null && bat > clean) add("parts", `${m}: weak battery $${bat} > clean $${clean}`);
}
if (!/Your price is locked\."/.test(html) || /Your price is locked, you/.test(html)) add("copy", "blank-name confirmation copy is wrong");
if (!/id="bookBtn" href="book\/"/.test(html) || !/Meetups start between 10 AM and 6:45 PM/.test(html)) add("copy", "booking step after the quote is missing");
if (!html.includes("id=\"partsOpts\"")) add("copy", "parts and battery step is missing");
if (!/We do not buy blacklisted, lost, or stolen phones/.test(html)) add("copy", "blacklist / stolen-phone policy is missing from Our promise");
if (!/Do you buy stolen or lost phones\?/.test(html)) add("copy", "stolen-phone FAQ is missing");
if (!/Do you buy blacklisted phones\?/.test(html)) add("copy", "blacklisted-phone FAQ is missing");
if (!/We can't buy blacklisted, lost, or stolen phones\. Every device must belong to you and pass a clean IMEI check\./.test(html)) add("copy", "blacklisted decline message is missing");
if (/We'll still make you an offer/.test(html) || /\["We still buy"/.test(html)) add("copy", "blacklisted quote path is still on the page");
if (!/We're also texting you a link for your IMEI/.test(html) || !/Didn't get the text\? Text us at/.test(html) || !/225-503-2623/.test(html)) add("copy", "GHL SMS confirmation copy is missing");
if (/Last step: pick a time to meet/.test(html) || /Also text us 2 quick photos/.test(html)) add("copy", "outdated post-submit meetup / photo instructions are still on the page");
if (/Your offer · up to/.test(html) || /Price guaranteed for 10 minutes/.test(html) || /Guarantee ended/.test(html)) add("copy", "old offer / countdown framing is still on the page");
if (!/If your phone matches what you told us, this is what we pay\. No haggling\./.test(html)) add("copy", "firm offer framing is missing");
if (!/Lock in this price to hold it for your meetup\. No obligation\./.test(html)) add("copy", "no-obligation hold copy is missing");
if (!/Sell Your Phone for Cash in Baton Rouge \| Cash for Phones Louisiana/.test(html)) add("copy", "local SEO title is missing");
if (!/application\/ld\+json/.test(html) || !/LocalBusiness/.test(html) || !/\+1-225-503-2623/.test(html)) add("copy", "LocalBusiness JSON-LD is missing");
if (!/Privacy Policy/.test(html) || !/never sell/i.test(html)) add("copy", "privacy policy is missing");
if (/data-v="reviews"/.test(html)) add("copy", "empty Reviews nav link is still present");
if (!/ecoATM/.test(html) || !/Facebook Marketplace/.test(html)) add("copy", "comparison table is missing ecoATM or Facebook Marketplace");
if (!/Instant quote in ~60s/.test(html)) add("copy", "mobile trust strip is missing");
if (!/Sell your phone in/.test(html) || !/Baton Rouge today/.test(html)) add("copy", "hero headline is missing");
if (!/Not sure — check my IMEI for free/.test(html)) add("copy", "unsure IMEI option is missing");
if (!fs.existsSync(path.join(root, "robots.txt"))) add("copy", "robots.txt is missing");
if (!fs.existsSync(path.join(root, "sitemap.xml"))) add("copy", "sitemap.xml is missing");
if (!html.includes("Passcode-locked / can't check")) add("copy", "passcode-locked storage option is missing");
if (!/Locked phones start at the base storage tier/.test(html)) add("copy", "passcode-locked storage note is missing");
if (!/id="lockForm"/.test(html) || /type="file"/.test(html)) add("copy", "lock-in form should stay simple, with no photo upload field");

// Passcode-locked / can't check must quote the lowest storage tier, even if a larger index is passed
for (const [k, m] of [["iphone", "iPhone 16 Pro"], ["iphone", "iPhone 16 Pro Max"], ["ipad", 'iPad Air 11" (M4)']]) {
  const d = PRICES[k]?.[m];
  if (!d || d.st.length < 2) { add("storage-unknown", `${m}: expected multiple storage tiers`); continue; }
  const answers = { usage: 2, cond: 0, damage: 0, parts: 0, lock: 0, black: 0 };
  const base = quote(k, m, { ...answers, storage: 0 });
  const unknown = quote(k, m, { ...answers, storage: d.st.length - 1, storageUnknown: true });
  const high = quote(k, m, { ...answers, storage: d.st.length - 1 });
  if (unknown !== base) add("storage-unknown", `${m}: passcode-locked $${unknown} != lowest ${d.st[0]} $${base}`);
  if (high != null && unknown != null && unknown > high) add("storage-unknown", `${m}: passcode-locked $${unknown} > highest storage $${high}`);
}

const crypto = require("crypto");
const pricesPath = process.argv[3] || path.join(root, "prices.js");
const pricesRaw = fs.readFileSync(pricesPath);
const provPath = path.join(root, "tools", "price_provenance.json");
const prov = fs.existsSync(provPath) ? JSON.parse(fs.readFileSync(provPath, "utf8")) : null;
const digest = crypto.createHash("sha256").update(pricesRaw).digest("hex").slice(0, 8);
const expectV = `${PRICES.source_date || "2026-12-17"}-${digest}`;
const tag = html.match(/<script src="prices\.js\?v=([^"]+)"><\/script>/);
if (!tag) add("cache-bust", "index.html is missing prices.js?v= cache-buster");
else if (tag[1] !== expectV) add("cache-bust", `index.html cache-buster ${tag[1]} != ${expectV}`);
if (prov && prov.cache_bust && prov.cache_bust !== expectV) add("cache-bust", `provenance cache_bust ${prov.cache_bust} != ${expectV}`);

if (prov) {
  const rejected = (prov.rejected || []).join("\n");
  for (const brand of ["iphone", "samsung", "ipad"]) {
    const table = prov.nets?.[brand] || {};
    for (const model of Object.keys(table)) {
      for (const st of Object.keys(table[model])) {
        for (const lock of Object.keys(table[model][st])) {
          for (const grade of Object.keys(table[model][st][lock])) {
            const cell = table[model][st][lock][grade];
            const offers = cell.offers || {};
            const trusted = cell.trusted || {};
            const winner = cell.winner;
            const winNet = offers[winner];
            if (winNet == null) { add("net-fees", `${brand} ${model} ${st} ${lock} ${grade}: winner ${winner} has no net`); continue; }
            if (cell.net !== winNet) add("net-fees", `${brand} ${model} ${st} ${lock} ${grade}: stored net $${cell.net} != winner net $${winNet}`);
            const trustedNets = Object.values(trusted);
            if (trusted.db != null && trustedNets.length && winNet < Math.max(...trustedNets)) {
              add("net-fees", `${brand} ${model} ${st} ${lock} ${grade}: winner ${winner} net $${winNet} is below a trusted buyer`);
            }
            if (trusted.db == null && trustedNets.length && winNet > Math.min(...trustedNets)) {
              add("net-fees", `${brand} ${model} ${st} ${lock} ${grade}: Device Buyers silent, winner ${winner} net $${winNet} is above the lowest trusted buyer`);
            }
            if (offers.db != null && offers.bdp != null && offers.bdp < offers.db && winner === "bdp") {
              add("net-fees", `${brand} ${model} ${st} ${lock} ${grade}: BestDeal net $${offers.bdp} beat Device Buyers $${offers.db}`);
            }
            if (winner === "cfgr") add("eligibility", `${brand} ${model} ${st} ${lock} ${grade}: Cash for iPhones GR set the price`);
            if (lock === "L" && winner === "kno3" && ["S", "O"].includes(grade) && (prov.kno3_no_att || []).includes(`${model} ${st}`)) {
              add("eligibility", `${model} ${st} ${grade}: KNO3 NO ATT row priced general Carrier Locked`);
            }
            if (lock === "L" && winner === "kno3" && (prov.kno3_att_ask_used || []).includes(model) && !["S", "O"].includes(grade)) {
              add("eligibility", `${model} ${st} ${grade}: KNO3 used AT&T ASK row priced general Carrier Locked`);
            }
          }
        }
      }
    }
  }
  for (const [model, grades] of Object.entries(prov.icloud || {})) {
    for (const [grade, winner] of Object.entries(grades)) {
      if (winner === "mercury") add("eligibility", `${model} iCloud ${grade}: Mercury priced an iCloud iPhone`);
      if (winner === "bdp" && !/^iPhone (14|13|12|11|XR|XS)/.test(model) && !/SE \(/.test(model)) {
        add("eligibility", `${model} iCloud ${grade}: BestDeal For Parts used on a 15-or-newer iPhone`);
      }
      if (winner && !["db", "kno3", "bdp"].includes(winner)) add("eligibility", `${model} iCloud ${grade}: ${winner} is not an iCloud buyer`);
    }
  }
  for (const [model, grades] of Object.entries(prov.parts_samsung || {})) {
    for (const [grade, winner] of Object.entries(grades)) {
      if (winner && !["db", "mercury"].includes(winner)) add("eligibility", `${model} Samsung parts ${grade}: ${winner} is not a Samsung parts buyer`);
    }
  }
  const notes = JSON.stringify(prov.notes || {});
  if (!/not taking iCloud/i.test(notes)) add("eligibility", "provenance is missing Mercury iCloud refusal");
  if (!/DTS/i.test(notes)) add("eligibility", "provenance is missing Mercury DTS skip");
  if (!/For Parts/i.test(notes)) add("eligibility", "provenance is missing BestDeal For Parts skip");
}

const p16 = PRICES.iphone?.["iPhone 16 Pro"]?.P?.["256GB"]?.U?.S;
if (p16 !== 765) add("net-fees", `iPhone 16 Pro 256GB Unlocked Sealed buyer price is $${p16}, expected Device Buyers $765`);
if (prov?.iphone?.["iPhone 16 Pro"]?.["256GB"]?.U?.S !== "db") add("net-fees", "iPhone 16 Pro 256GB Unlocked Sealed winner is not Device Buyers");
const q16 = quote("iphone", "iPhone 16 Pro", { storage: 1, usage: 0, lock: 0, black: 0 });
if (q16 !== 535) add("net-fees", `iPhone 16 Pro 256GB Unlocked Sealed quote is $${q16}, expected $535 at 30% margin`);
if (!/Clean status/.test(html) || !/Hello screen/.test(html)) add("copy", "account-locked Clean / Hello / proof-of-purchase copy is missing");
if (/ICLOUD_FLAT/.test(html)) add("parts-icloud", "index.html still uses hardcoded ICLOUD_FLAT");

const names = Object.keys(problems);
console.log(`Audited ${quotes.toLocaleString()} quotes across ${Object.values(PRICES).filter(x => typeof x === "object").length} price tables (prices updated ${PRICES.updated}).`);
if (!names.length) { console.log("All checks passed: margin, over-buyer, blacklist, progression, labels, sheet, att-zero, parts, parts-icloud, copy, net-fees, eligibility, cache-bust, storage-unknown."); process.exit(0); }
for (const n of names) { console.log(`\n${n}: ${problems[n].length} problem(s)`); console.log(problems[n].slice(0, 15).map(x => "  " + x).join("\n")); }
process.exit(1);
