/* Build the offer sheet the GoHighLevel chat bot reads: offers/index.html and offers.txt.

Usage: node tools/build_offers.js [index.html] [prices.js]
Run it after every price refresh (the 12-hour price audit does), so the sheet always matches the site.

Every number comes from the page's own quote(), so the bot can never offer more than the site.
Each condition shows three numbers, open -> counter -> max:
  open     what the bot offers first: the site's quote, 25% under the buyer sheet
  counter  its one step up when the seller pushes back
  max      walk-away price: 20% under the buyer sheet, never less than $50 profit
Buyer sheet prices are left out on purpose, so the bot can't leak them.
*/
const fs = require("fs"), path = require("path");
const root = path.join(__dirname, "..");
const html = fs.readFileSync(process.argv[2] || path.join(root, "index.html"), "utf8");
global.window = {}; global.document = { documentElement: { dataset: {} } }; eval(fs.readFileSync(process.argv[3] || path.join(root, "prices.js"), "utf8"));
const PRICES = window.PRICES;

// Same extraction as tools/audit.js: price with the page's live code
const pick = (a, b) => { const i = html.indexOf(a), j = html.indexOf(b, i); if (i < 0 || j < 0) throw new Error("offers: can't find " + a); return html.slice(i, j); };
const code = [pick("const MARGIN", "const TEXT_TO"), pick("const GRADES =", "function estimate()")].join("\n").replace(/^const /gm, "var ");
const { quote, WALKAWAY_MARGIN } = new Function("PRICES", "window", code + "\nreturn { quote, WALKAWAY_MARGIN };")(PRICES, window);

// open = the site's quote (25% under the buyer), max = walk-away (20% under), counter = halfway
const ladder = (open, max) => {
  if (open == null) return "text offer";
  if (max == null || max <= open + 5) return `${open} (no haggle)`;
  const counter = open + Math.floor((max - open) / 2 / 5) * 5;
  return `${open} > ${counter} > ${max}`;
};
const both = (brand, model, a) => ladder(quote(brand, model, a), quote(brand, model, a, WALKAWAY_MARGIN));
const CONDS = [ // label, answers in the site's quote flow
  ["Sealed", { usage: 0 }], ["Open box", { usage: 1 }],
  ["Like new", { usage: 2, cond: 0, damage: 0 }], ["Good", { usage: 2, cond: 1, damage: 0 }], ["Fair", { usage: 2, cond: 2, damage: 0 }],
  ["Cracked screen", { usage: 2, cond: 1, damage: 1 }], ["Cracked back", { usage: 2, cond: 1, damage: 2 }], ["Screen and back cracked", { usage: 2, cond: 1, damage: 3 }],
  ["Something doesn't work", { usage: 2, cond: 1, damage: 4 }]
]; // won't turn on is left out: dead phones go to Hen
const LOCKS = [["Unlocked", 0], ["Carrier locked", 1], ["Financed", 2]];
const BRANDS = [["iphone", "iPhones"], ["samsung", "Samsung Galaxy"], ["ipad", "iPads"]];

const now = new Date(), stamp = now.toLocaleString("en-US", { timeZone: "America/Chicago", dateStyle: "medium", timeStyle: "short" }) + " CT";
const sections = [];
for (const [brand, title] of BRANDS) {
  const lines = [];
  for (const model in PRICES[brand]) {
    const d = PRICES[brand][model];
    // Quick price: the first number the bot gives when a seller only names the model
    const top = quote(brand, model, { storage: 0, lock: 0, black: 0, usage: 2, cond: 0, damage: 0 });
    const base = d.st[0] === "*" ? "" : `${d.st[0]}, `;
    lines.push(top ? `${model} | QUICK PRICE | up to $${top} (${base}unlocked, used, no cracks, everything works). Damage or a carrier lock bring it down. It does not have to be paid off. We do not buy blacklisted, lost, or stolen phones.` : `${model} | QUICK PRICE | no set price, hand off to Hen`);
    d.st.forEach((st, si) => {
      const name = st === "*" ? `${model} (any storage)` : `${model} ${st}`;
      for (const [lockName, lock] of LOCKS) {
        const parts = CONDS.map(([c, a]) => `${c} ${both(brand, model, { storage: si, lock, black: 0, ...a })}`);
        lines.push(`${name} | ${lockName} | ${parts.join("; ")}; Won't turn on: hand off to Hen`);
      }
      {
        const icConds = [
          ["Like new", { usage: 2, cond: 0, damage: 0, parts: 0 }],
          ["Cracked screen", { usage: 2, cond: 1, damage: 1, parts: 0 }],
          ["Cracked back", { usage: 2, cond: 1, damage: 2, parts: 0 }],
          ["Screen and back cracked", { usage: 2, cond: 1, damage: 3, parts: 0 }],
          ["Something doesn't work", { usage: 2, cond: 1, damage: 4, parts: 0 }],
          ["Won't turn on", { usage: 2, cond: 1, damage: 5, parts: 0 }]
        ];
        const icParts = icConds.map(([c, a]) => `${c} ${both(brand, model, { storage: si, lock: 3, black: 0, ...a })}`);
        const lockName = brand === "iphone" ? "iCloud locked" : "Account locked";
        lines.push(`${name} | ${lockName} | ${icParts.join("; ")}. Clean status only, not Lost or Stolen, restored to Hello, proof of purchase and ID required.`);
      }
    });
  }
  sections.push([title, lines]);
}

const rules = [
  `Cash for Phones Louisiana offer sheet. Updated ${stamp} (prices dated ${PRICES.updated}).`,
  "QUICK PRICE lines give the first number to say when a seller only names the model: smallest storage, unlocked, used, no damage.",
  "Each other line is one phone: model and storage | lock status | condition, then three dollar amounts: OPEN > COUNTER > MAX.",
  "OPEN is the first offer. COUNTER is the one step up if the seller pushes back. MAX is the most we ever pay for that phone in that condition. Never go above MAX.",
  "All offers are \"up to\" amounts, confirmed after a quick in-person check. Payment is cash, Cash App or Zelle.",
  "\"text offer\" means there is no set price: hand off to Hen. We do not buy blacklisted, lost, or stolen phones. Prepaid-carrier (Straight Talk, Tracfone, Total, Xfinity) and other brands: hand off to Hen. Account-locked / iCloud / MDM / Knox phones are parts quotes: Clean status only, not Lost or Stolen, restored to the Hello screen, proof of purchase and ID required. Anything under $10 or under $50 profit is a text offer.",
  "Conditions: Like new = no visible scratches. Good = light scratches. Fair = heavy scratches or dents. Something doesn't work = Face ID, camera, speaker, buttons or charging. Financed = still paying it off, same price as carrier locked. A phone does not have to be paid off. Aftermarket screens and batteries under 80% are confirmed at inspection and can lower the offer."
];
const txt = [...rules, "", ...sections.flatMap(([t, l]) => [`== ${t} ==`, ...l, ""])].join("\n");
const esc = s => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const page = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>Offer sheet | Cash for Phones Louisiana</title>
<style>body{font:15px/1.5 system-ui,sans-serif;margin:0 auto;max-width:1100px;padding:16px;color:#1d1530;background:#fff}h1{font-size:22px}h2{font-size:18px;margin-top:28px}p{margin:4px 0}li{margin:3px 0}</style>
</head><body>
<h1>Cash for Phones Louisiana offer sheet</h1>
${rules.map(r => `<p>${esc(r)}</p>`).join("\n")}
${sections.map(([t, l]) => `<h2>${esc(t)}</h2>\n<ul>\n${l.map(x => `<li>${esc(x)}</li>`).join("\n")}\n</ul>`).join("\n")}
</body></html>
`;
fs.mkdirSync(path.join(root, "offers"), { recursive: true });
fs.writeFileSync(path.join(root, "offers", "index.html"), page);
fs.writeFileSync(path.join(root, "offers.txt"), txt);
console.log(`offers: ${sections.reduce((n, [, l]) => n + l.length, 0)} lines, ${Math.round(txt.length / 1024)} KB (prices ${PRICES.updated})`);
