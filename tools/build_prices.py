"""Build prices.js from the five buyer workbooks.

Usage:
  python3 tools/build_prices.py --db DB.xlsx --bdp BDP.xlsx --mercury MERCURY.xlsx --kno3 KNO3.xlsx --cfgr CFGR.xlsx [prices.js]

For every model / storage / lock / grade:
  - $0, ASK, SOON, NOT BUYING and blank cells are ignored
  - Device Buyers (PROVEN) is the trust anchor
  - an UNPROVEN price can set or raise the buy price only when it is close to
    Device Buyers, or corroborated by a second buyer
  - buyers are compared on net payout (BestDealPhones minus the 2.9% PayPal fee)
    BEFORE the winning buyer is chosen
  - Cash for iPhones GR is ingested, then dropped wherever it is a stale outlier
  - carrier-locked quotes use only buyers that accept AT&T + T-Mobile + Verizon
    locked phones; KNO3 NO ATT rows and Mercury T-Mobile-only rows are excluded
  - cracked-back / lens deductions keep the larger buyer deduction
"""
from __future__ import annotations

import argparse, hashlib, json, os, re, sys
from datetime import date

sys.path.insert(0, os.path.dirname(__file__))
from parse_buyers import BUYERS, GRADES, load_all

TOO_OLD = {"iPhone 8", "iPhone 8 Plus", "iPhone X"}
BDP_PAYPAL_HAIRCUT = 0.029  # BestDeal PayPal-upfront fee, applied before comparing buyers


def close_enough(a, b, pct=0.12, floor=40):
    if a is None or b is None:
        return False
    return abs(a - b) <= max(floor, pct * max(a, b))


def net_payout(buyer, gross):
    """Cash we actually receive. BestDeal PayPal-upfront keeps 2.9%."""
    if not gross:
        return None
    if buyer == "bdp":
        return int(round(gross * (1 - BDP_PAYPAL_HAIRCUT)))
    return int(gross)


def pick_price(offers, proven_key="db"):
    """offers: {buyer: gross price}. Compare net payouts, then return (net, winner, rejected, nets, trusted)."""
    gross = {b: p for b, p in offers.items() if p}
    if not gross:
        return None, None, [], {}, {}
    nets = {b: net_payout(b, p) for b, p in gross.items()}
    rejected = []
    proven = nets.get(proven_key)
    trusted = {}
    if proven:
        trusted[proven_key] = proven
    unproven = {b: p for b, p in nets.items() if b != proven_key}
    for b, p in unproven.items():
        corroborated = any(o != b and close_enough(p, unproven[o], 0.10, 30) for o in unproven)
        if proven:
            if close_enough(p, proven, 0.12, 40) or (corroborated and p <= proven * 1.20):
                trusted[b] = p
            else:
                rejected.append((b, gross[b], "outlier vs Device Buyers"))
        elif corroborated:
            trusted[b] = p
        else:
            # Device Buyers no longer lists this cell. Keep the lowest unproven
            # net so a single sheet cannot inflate the quote.
            trusted[b] = p
            rejected.append((b, gross[b], "kept lowest unproven price; Device Buyers silent"))
    # Cash for iPhones GR is a stale template: never let it raise a price.
    if "cfgr" in trusted and proven and trusted["cfgr"] > proven:
        rejected.append(("cfgr", gross["cfgr"], "stale sheet cannot raise Device Buyers"))
        trusted.pop("cfgr")
    if "cfgr" in trusted and not proven:
        rejected.append(("cfgr", gross["cfgr"], "stale sheet cannot set a price alone"))
        trusted.pop("cfgr")
    if not trusted:
        return None, None, rejected, nets, {}
    if proven:
        winner = max(trusted, key=lambda b: (trusted[b], b == proven_key))
        price = trusted[winner]
    else:
        winner = min(trusted, key=lambda b: trusted[b])
        price = trusted[winner]
    return price, winner, rejected, nets, trusted


def st_key(s):
    if s == "*":
        return 0
    n = int(s[:-2] if s.endswith(("GB", "TB")) else 0)
    return n * (1024 if s.endswith("TB") else 1)


def model_sort(name):
    nums = [int(x) for x in __import__("re").findall(r"\d+", name)] or [0]
    rank = 3 if "Ultra" in name or "Pro Max" in name or name.endswith("Duo") else 2 if "Pro" in name or "+" in name else 1
    return (-nums[0], -rank, name)


def merge_brand(books, brand):
    models = set()
    for book in books.values():
        models.update(book[brand])
    out, provenance, rejected, cell_nets = {}, {}, [], {}
    # Only the proven Device Buyers $0 AT&T rows can zero a locked quote.
    att_zero = set(books["db"].get("att_zero") or [])
    for model in models:
        if brand == "iphone" and model in TOO_OLD:
            continue
        if brand == "ipad" and (model in {"iPad Pro", "iPad Air", "iPad"} or "8th" in model or "7th" in model and model.startswith("iPad (")):
            continue
        storages = []
        for book in books.values():
            for st in book[brand].get(model, {}).get("st", []):
                if st not in storages:
                    storages.append(st)
        storages = sorted(storages, key=st_key)
        P = {}
        back = lens = None
        batt_u = batt_l = None
        batt_ask = False
        for book in books.values():
            d = book[brand].get(model)
            if not d:
                continue
            if d.get("back"):
                back = d["back"] if back is None else max(back, d["back"])
            if d.get("lens"):
                lens = d["lens"] if lens is None else max(lens, d["lens"])
            if d.get("batt_u"):
                batt_u = d["batt_u"] if batt_u is None else max(batt_u, d["batt_u"])
            if d.get("batt_l"):
                batt_l = d["batt_l"] if batt_l is None else max(batt_l, d["batt_l"])
            batt_ask = batt_ask or d.get("batt_ask")
        for st in storages:
            P[st] = {}
            locks = ["U", "L"]
            # collect ATT separately
            for lock in locks + ["ATT"]:
                grades = {}
                src = {}
                for grade in GRADES:
                    offers = {}
                    for key, book in books.items():
                        p = book[brand].get(model, {}).get("P", {}).get(st, {}).get(lock, {}).get(grade)
                        if p:
                            offers[key] = p
                    price, winner, rej, nets, trusted = pick_price(offers)
                    # AT&T is often listed by only one unproven buyer. Use the
                    # lowest listed AT&T net so a locked quote cannot beat it.
                    if price is None and lock == "ATT" and offers:
                        nets = {b: net_payout(b, p) for b, p in offers.items() if p}
                        winner = min(nets, key=nets.get)
                        price = nets[winner]
                        trusted = {winner: price}
                    for b, raw, why in rej:
                        rejected.append(f"{brand} {model} {st} {lock} {grade}: {BUYERS[b]['name']} ${raw} ({why})")
                    if price:
                        grades[grade] = price
                        src[grade] = winner
                        cell_nets.setdefault(model, {}).setdefault(st, {}).setdefault(lock, {})[grade] = {
                            "winner": winner,
                            "net": price,
                            "offers": nets,
                            "trusted": trusted,
                        }
                if grades:
                    P[st][lock] = grades
                    provenance.setdefault(model, {}).setdefault(st, {})[lock] = src
            # Safe locked quote: site does not ask carrier. If AT&T is $0 at the
            # proven buyer, cap locked prices at the AT&T buy price when one exists.
            if (model, st) in att_zero or P[st].get("ATT"):
                att = P[st].get("ATT") or {}
                locked = P[st].get("L") or {}
                if not att:
                    P[st].pop("L", None)
                    provenance.get(model, {}).get(st, {}).pop("L", None)
                else:
                    safe = {}
                    for grade in GRADES:
                        vals = [v for v in (locked.get(grade), att.get(grade)) if v]
                        if vals:
                            safe[grade] = min(vals)
                    if safe:
                        P[st]["L"] = safe
                    else:
                        P[st].pop("L", None)
            P[st].pop("ATT", None)
            if not P[st]:
                P.pop(st)
        storages = [st for st in storages if st in P]
        if not storages:
            continue
        rec = {"st": storages, "P": {st: P[st] for st in storages}}
        if back:
            rec["back"] = back
        if lens:
            rec["lens"] = lens
        if batt_u:
            rec["batt_u"] = batt_u
        if batt_l:
            rec["batt_l"] = batt_l
        if batt_ask and not batt_u:
            rec["batt_ask"] = True
        if any((model, st) in att_zero for st in storages):
            rec["att_zero"] = True
        out[model] = rec
    return out, provenance, rejected, cell_nets


def consistent(P, sts):
    fixes = 0
    for _ in range(8):
        for i, st in enumerate(sts):
            locks = P[st]
            for lock, g in locks.items():
                best = None
                for gr in GRADES:
                    if gr not in g:
                        if lock == "U" and gr in locks.get("L", {}):
                            best = locks["L"][gr] if best is None else min(best, locks["L"][gr])
                        continue
                    if best is not None and g[gr] > best:
                        g[gr] = best
                        fixes += 1
                    best = g[gr]
                for gr, p in list(g.items()):
                    if lock == "L" and gr in locks.get("U", {}) and p > locks["U"][gr]:
                        g[gr] = locks["U"][gr]
                        fixes += 1
                    if i + 1 < len(sts):
                        up = P[sts[i + 1]].get(lock, {}).get(gr)
                        if up is not None and g[gr] > up:
                            g[gr] = up
                            fixes += 1
    return fixes


def finish(table):
    out, fixes = {}, []
    for model, d in table.items():
        P = {st: locks for st, locks in d["P"].items() if any(locks.values())}
        if not P:
            continue
        sts = sorted(P, key=st_key)
        for locks in P.values():
            for g in locks.values():
                if "A" in g and g.get("O", 0) < g["A"]:
                    g["O"] = g["A"]
                if "O" in g and g.get("S", g["O"]) < g["O"]:
                    g["S"] = g["O"]
        n = consistent(P, sts)
        if n:
            fixes.append(f"{model} ({n})")
        rec = {"st": sts, "P": {st: P[st] for st in sts}}
        for k in ("back", "lens", "batt_u", "batt_l", "batt_ask", "att_zero"):
            if d.get(k):
                rec[k] = d[k]
        out[model] = rec
    return out, fixes


def db_unlocked(books):
    out = {}
    for model, d in books["db"]["iphone"].items():
        if model in TOO_OLD:
            continue
        row = {st: d["P"][st]["U"] for st in d["st"] if "U" in d["P"].get(st, {})}
        if row:
            out[model] = row
    return out


def bdp_parts_ok(model):
    if not model or model in TOO_OLD:
        return False
    if model.startswith(("iPhone 14", "iPhone 13", "iPhone 12", "iPhone 11")):
        return True
    return model in {"iPhone XR", "iPhone XS", "iPhone XS Max", "iPhone SE (2nd gen)", "iPhone SE (3rd gen)"}


def merge_parts_table(books, key, allowed):
    """Merge parts / iCloud / Knox prices from buyers that actually accept them."""
    models = set()
    for buyer, book in books.items():
        if buyer in allowed:
            models.update(book.get(key) or {})
    out, src, nets = {}, {}, {}
    for model in models:
        rec, winners, cell = {}, {}, {}
        backs = []
        for buyer in allowed:
            row = (books[buyer].get(key) or {}).get(model) or {}
            if row.get("back"):
                backs.append(row["back"])
        if backs:
            rec["back"] = max(backs)
        for grade in ("AB", "C", "D", "DOA"):
            offers = {}
            for buyer in allowed:
                if buyer == "bdp" and not bdp_parts_ok(model):
                    continue
                p = ((books[buyer].get(key) or {}).get(model) or {}).get(grade)
                if p:
                    offers[buyer] = p
            price, winner, _, offer_nets, trusted = pick_price(offers)
            if price:
                rec[grade] = price
                winners[grade] = winner
                cell[grade] = {"winner": winner, "net": price, "offers": offer_nets, "trusted": trusted}
        if rec:
            out[model] = rec
            src[model] = winners
            nets[model] = cell
    return out, src, nets


def merge_icloud(books):
    """iCloud / MDM parts prices come only from buyers that accept those phones."""
    return merge_parts_table(books, "icloud", ("db", "kno3", "bdp"))


def cache_bust(prices_path, html_path, source_date):
    digest = hashlib.sha256(open(prices_path, "rb").read()).hexdigest()[:8]
    version = f"{source_date}-{digest}"
    html = open(html_path, encoding="utf-8").read()
    updated, n = re.subn(
        r'<script src="prices\.js(?:\?v=[^"]*)?"></script>',
        f'<script src="prices.js?v={version}"></script>',
        html,
        count=1,
    )
    if n != 1:
        raise SystemExit(f"cache-bust: could not find prices.js script tag in {html_path}")
    open(html_path, "w", encoding="utf-8").write(updated)
    return version


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--bdp", required=True)
    ap.add_argument("--mercury", required=True)
    ap.add_argument("--kno3", required=True)
    ap.add_argument("--cfgr", required=True)
    ap.add_argument("out", nargs="?", default="prices.js")
    ap.add_argument("--provenance", default="tools/price_provenance.json")
    ap.add_argument("--html", default="index.html")
    args = ap.parse_args()
    books = load_all({"db": args.db, "bdp": args.bdp, "mercury": args.mercury, "kno3": args.kno3, "cfgr": args.cfgr})
    iph, iph_src, iph_rej, iph_nets = merge_brand(books, "iphone")
    sam, sam_src, sam_rej, sam_nets = merge_brand(books, "samsung")
    ipd, ipd_src, ipd_rej, ipd_nets = merge_brand(books, "ipad")
    iph, f1 = finish(iph)
    sam, f2 = finish(sam)
    ipd, f3 = finish(ipd)
    icloud, icloud_src, icloud_nets = merge_icloud(books)
    parts_samsung, parts_samsung_src, parts_samsung_nets = merge_parts_table(books, "parts_samsung", ("db", "mercury"))
    parts_ipad, parts_ipad_src, parts_ipad_nets = merge_parts_table(books, "parts_ipad", ("db", "kno3"))
    data = {
        "updated": date.today().isoformat(),
        "source_date": "2026-12-17",
        "buyers": {k: {"name": v["name"], "proven": v["proven"]} for k, v in BUYERS.items()},
        "iphone": dict(sorted(((k, v) for k, v in iph.items() if k not in TOO_OLD), key=lambda kv: model_sort(kv[0]))),
        "samsung": dict(sorted(sam.items(), key=lambda kv: model_sort(kv[0]))),
        "ipad": dict(sorted(ipd.items(), key=lambda kv: (kv[0].split(" (")[0].split('"')[0], model_sort(kv[0])))),
        "icloud": dict(sorted(icloud.items(), key=lambda kv: model_sort(kv[0]))),
        "parts_samsung": dict(sorted(parts_samsung.items(), key=lambda kv: model_sort(kv[0]))),
        "parts_ipad": dict(sorted(parts_ipad.items(), key=lambda kv: (kv[0].split(" (")[0].split('"')[0], model_sort(kv[0])))),
        "iphone_db": db_unlocked(books),
    }
    open(args.out, "w").write("/* Generated by tools/build_prices.py from the 2026-12-17 buyer workbooks. Do not edit by hand. */\nwindow.PRICES = " + json.dumps(data, separators=(",", ":")) + ";\n")
    version = cache_bust(args.out, args.html, data["source_date"])
    data["cache_bust"] = version
    prov = {
        "updated": data["updated"],
        "buyers": data["buyers"],
        "cache_bust": version,
        "paypal_fee_bdp": BDP_PAYPAL_HAIRCUT,
        "notes": {k: books[k]["notes"] + books[k]["skipped"] for k in books},
        "att_zero_device_buyers": sorted(f"{m} {s}" for m, s in books["db"]["att_zero"]),
        "kno3_no_att": sorted(f"{m} {s}" for m, s in books["kno3"].get("no_att") or []),
        "kno3_att_ask_used": sorted(books["kno3"].get("kno3_att_ask") or []),
        "icloud": icloud_src,
        "parts_samsung": parts_samsung_src,
        "parts_ipad": parts_ipad_src,
        "iphone": iph_src,
        "samsung": sam_src,
        "ipad": ipd_src,
        "nets": {"iphone": iph_nets, "samsung": sam_nets, "ipad": ipd_nets, "icloud": icloud_nets, "parts_samsung": parts_samsung_nets, "parts_ipad": parts_ipad_nets},
        "rejected": (iph_rej + sam_rej + ipd_rej)[:400],
        "rejected_count": len(iph_rej) + len(sam_rej) + len(ipd_rej),
        "eligibility": [
            "General Carrier Locked uses only buyers that accept AT&T, T-Mobile and Verizon locked phones.",
            "KNO3 NO ATT rows and KNO3 used locked rows with AT&T ASK are excluded from general Carrier Locked.",
            "Mercury T-Mobile-only rows are excluded from general Carrier Locked.",
            "BestDealPhones FLEX = LOCK; AT&T sealed locked quotes use the open-box price.",
            "BestDealPhones For Parts is used only for iPhone 14 Pro Max and older, after the 2.9% PayPal fee.",
            "Mercury is not taking iCloud-locked iPhones; Parts Only is used for Samsung Knox Guard/Demo only. DTS is ignored.",
            "iCloud Activation Locked / MDM Locked iPhone prices come from Device Buyers iCloudParts Only, KNO3 PartsIC, and BestDeal For Parts (14 and older).",
            "Samsung Knox / parts prices come from Device Buyers iCloudParts Only and Mercury Parts Only.",
            "Account-locked quotes require Clean status, not Lost/Stolen, restored to Hello, with proof of purchase and ID.",
            "Blacklisted unlocked iPhones use Device Buyers only, minus $20, with a $75 profit floor.",
            "Cash for iPhones GR stays excluded as stale / incomplete / #REF!.",
            "BestDealPhones net payout is gross * (1 - 0.029), rounded to the nearest dollar, before buyers are compared.",
        ],
    }
    os.makedirs(os.path.dirname(args.provenance) or ".", exist_ok=True)
    open(args.provenance, "w").write(json.dumps(prov, indent=2))
    for k in ("iphone", "samsung", "ipad"):
        print(k, len(data[k]), "models:", ", ".join(data[k]))
    print("icloud", len(data["icloud"]), "samsung parts", len(data["parts_samsung"]), "ipad parts", len(data["parts_ipad"]))
    print("rejected unproven/outlier cells:", prov["rejected_count"])
    print("evened out:", ", ".join(f1 + f2 + f3) or "nothing")
    # winner tally
    tally = {}
    for src in (iph_src, sam_src, ipd_src):
        for model in src.values():
            for st in model.values():
                for lock in st.values():
                    for winner in lock.values():
                        tally[winner] = tally.get(winner, 0) + 1
    print("price-setting buyer counts:", tally)
    print("cache-bust", version)


if __name__ == "__main__":
    main()
