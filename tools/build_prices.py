"""Build prices.js from the five buyer workbooks.

Usage:
  python3 tools/build_prices.py --db DB.xlsx --bdp BDP.xlsx --mercury MERCURY.xlsx --kno3 KNO3.xlsx --cfgr CFGR.xlsx [prices.js]

For every model / storage / lock / grade:
  - $0, ASK, SOON, NOT BUYING and blank cells are ignored
  - Device Buyers (PROVEN) is the trust anchor
  - an UNPROVEN price can set or raise the buy price only when it is close to
    Device Buyers, or corroborated by a second buyer
  - Cash for iPhones GR is ingested, then dropped wherever it is a stale outlier
  - carrier-locked quotes use the lower of generic locked and AT&T prices when
    AT&T is listed, because the site does not ask which carrier
  - cracked-back / lens deductions keep the larger buyer deduction
"""
from __future__ import annotations

import argparse, json, os, sys
from datetime import date

sys.path.insert(0, os.path.dirname(__file__))
from parse_buyers import BUYERS, GRADES, load_all

TOO_OLD = {"iPhone 8", "iPhone 8 Plus", "iPhone X"}
BDP_PAYPAL_HAIRCUT = 0.029  # BestDeal PayPal-upfront fee, applied when BDP alone sets the price


def close_enough(a, b, pct=0.12, floor=40):
    if a is None or b is None:
        return False
    return abs(a - b) <= max(floor, pct * max(a, b))


def pick_price(offers, proven_key="db"):
    """offers: {buyer: price}. Return (price, winner, rejected)."""
    offers = {b: p for b, p in offers.items() if p}
    if not offers:
        return None, None, []
    rejected = []
    proven = offers.get(proven_key)
    trusted = {}
    if proven:
        trusted[proven_key] = proven
    unproven = {b: p for b, p in offers.items() if b != proven_key}
    buyers = list(unproven)
    for b, p in unproven.items():
        corroborated = any(o != b and close_enough(p, unproven[o], 0.10, 30) for o in unproven)
        if proven:
            if close_enough(p, proven, 0.12, 40) or (corroborated and p <= proven * 1.20):
                trusted[b] = p
            else:
                rejected.append((b, p, "outlier vs Device Buyers"))
        elif corroborated:
            trusted[b] = p
        else:
            # Device Buyers no longer lists this cell. Keep the lowest unproven
            # price so a single sheet cannot inflate the quote.
            trusted[b] = p
            rejected.append((b, p, "kept lowest unproven price; Device Buyers silent"))
    # Cash for iPhones GR is a stale template: never let it raise a price.
    if "cfgr" in trusted and proven and trusted["cfgr"] > proven:
        rejected.append(("cfgr", trusted["cfgr"], "stale sheet cannot raise Device Buyers"))
        trusted.pop("cfgr")
    if "cfgr" in trusted and not proven:
        rejected.append(("cfgr", trusted["cfgr"], "stale sheet cannot set a price alone"))
        trusted.pop("cfgr")
    if not trusted:
        return None, None, rejected
    if proven:
        winner = max(trusted, key=lambda b: trusted[b])
        price = trusted[winner]
    else:
        winner = min(trusted, key=lambda b: trusted[b])
        price = trusted[winner]
    if winner == "bdp":
        price = int(price * (1 - BDP_PAYPAL_HAIRCUT))
    return price, winner, rejected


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
    out, provenance, rejected = {}, {}, []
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
                    price, winner, rej = pick_price(offers)
                    # AT&T is often listed by only one unproven buyer. Use the
                    # lowest listed AT&T price so a locked quote cannot beat it.
                    if price is None and lock == "ATT" and offers:
                        winner = min(offers, key=offers.get)
                        price = offers[winner]
                        if winner == "bdp":
                            price = int(price * (1 - BDP_PAYPAL_HAIRCUT))
                    for b, raw, why in rej:
                        rejected.append(f"{brand} {model} {st} {lock} {grade}: {BUYERS[b]['name']} ${raw} ({why})")
                    if price:
                        grades[grade] = price
                        src[grade] = winner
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
    return out, provenance, rejected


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--bdp", required=True)
    ap.add_argument("--mercury", required=True)
    ap.add_argument("--kno3", required=True)
    ap.add_argument("--cfgr", required=True)
    ap.add_argument("out", nargs="?", default="prices.js")
    ap.add_argument("--provenance", default="tools/price_provenance.json")
    args = ap.parse_args()
    books = load_all({"db": args.db, "bdp": args.bdp, "mercury": args.mercury, "kno3": args.kno3, "cfgr": args.cfgr})
    iph, iph_src, iph_rej = merge_brand(books, "iphone")
    sam, sam_src, sam_rej = merge_brand(books, "samsung")
    ipd, ipd_src, ipd_rej = merge_brand(books, "ipad")
    iph, f1 = finish(iph)
    sam, f2 = finish(sam)
    ipd, f3 = finish(ipd)
    data = {
        "updated": date.today().isoformat(),
        "source_date": "2026-12-17",
        "buyers": {k: {"name": v["name"], "proven": v["proven"]} for k, v in BUYERS.items()},
        "iphone": dict(sorted(((k, v) for k, v in iph.items() if k not in TOO_OLD), key=lambda kv: model_sort(kv[0]))),
        "samsung": dict(sorted(sam.items(), key=lambda kv: model_sort(kv[0]))),
        "ipad": dict(sorted(ipd.items(), key=lambda kv: (kv[0].split(" (")[0].split('"')[0], model_sort(kv[0])))),
        "icloud": books["db"]["icloud"],
        "iphone_db": db_unlocked(books),
    }
    open(args.out, "w").write("/* Generated by tools/build_prices.py from the 2026-12-17 buyer workbooks. Do not edit by hand. */\nwindow.PRICES = " + json.dumps(data, separators=(",", ":")) + ";\n")
    prov = {
        "updated": data["updated"],
        "buyers": data["buyers"],
        "notes": {k: books[k]["notes"] + books[k]["skipped"] for k in books},
        "att_zero_device_buyers": sorted(f"{m} {s}" for m, s in books["db"]["att_zero"]),
        "iphone": iph_src,
        "samsung": sam_src,
        "ipad": ipd_src,
        "rejected": (iph_rej + sam_rej + ipd_rej)[:400],
        "rejected_count": len(iph_rej) + len(sam_rej) + len(ipd_rej),
    }
    os.makedirs(os.path.dirname(args.provenance) or ".", exist_ok=True)
    open(args.provenance, "w").write(json.dumps(prov, indent=2))
    for k in ("iphone", "samsung", "ipad"):
        print(k, len(data[k]), "models:", ", ".join(data[k]))
    print("icloud", len(data["icloud"]))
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


if __name__ == "__main__":
    main()
