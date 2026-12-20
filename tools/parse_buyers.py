"""Parse the five buyer workbooks into normalized phone / tablet prices.

Every number comes from a cell on the sheet. ASK, SOON, NOT BUYING, $0, #REF!,
PENDING, OFFER and blank cells are treated as "no buy price".
"""
from __future__ import annotations

import re
from openpyxl import load_workbook

GRADES = ["S", "O", "A", "B", "BC", "C", "D", "DOA"]
TOO_OLD_PARTS = {"iPhone 8", "iPhone 8 Plus", "iPhone X"}
SKIP_TEXT = re.compile(
    r"^(ask|soon|pending|offer|n/?a|not buying|not buy|-|#ref!|#n/?a|coming soon)$",
    re.I,
)

BUYERS = {
    "db": {"name": "Device Buyers", "proven": True},
    "bdp": {"name": "BestDealPhones", "proven": False},
    "mercury": {"name": "Mercury", "proven": False},
    "kno3": {"name": "KNO3", "proven": False},
    "cfgr": {"name": "Cash for iPhones GR", "proven": False},
}


def money(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        n = float(v)
        return int(round(n)) if n > 0 else None
    s = str(v).strip().replace(",", "").replace("$", "")
    if not s or SKIP_TEXT.match(s):
        return None
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        n = float(s)
        return int(round(n)) if n > 0 else None
    return None


def cell_str(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def rows_of(wb, title):
    if not title or title not in wb.sheetnames:
        return []
    return [list(row) for row in wb[title].iter_rows(values_only=True)]


def find_sheet(wb, *needles):
    names = {n.lower().strip(): n for n in wb.sheetnames}
    for needle in needles:
        if needle.lower().strip() in names:
            return names[needle.lower().strip()]
    for n in wb.sheetnames:
        low = n.lower()
        if any(x in low for x in ("old", "original", "backup", "dont use")):
            continue
        if any(needle.lower() in low for needle in needles):
            return n
    return None


def storage_norm(s):
    m = re.search(r"(\d+)\s*(GB|G|TB|T)\b", str(s), re.I)
    if not m:
        return None
    return m.group(1) + ("TB" if m.group(2).upper().startswith("T") else "GB")


def storages_in(s):
    text = str(s)
    if "/" in text and re.search(r"\d", text):
        parts = re.split(r"\s*/\s*", text)
        out = []
        for p in parts:
            st = storage_norm(p if re.search(r"GB|TB|G|T", p, re.I) else p + "GB")
            if st:
                out.append(st)
        if out:
            return out
    st = storage_norm(text)
    return [st] if st else []


def iphone_name(raw):
    s = str(raw).upper().replace("IPHONE", " ").replace("I PHONE", " ")
    s = s.replace("PROMAX", "PRO MAX").replace("PRO-MAX", "PRO MAX")
    s = re.sub(r"[^A-Z0-9+ ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if re.search(r"\bDUO\b", s):
        return "iPhone Duo"
    if re.search(r"SE \(?(3RD|3|2022)", s) or re.search(r"\bSE 3", s) or s in {"SE3"}:
        return "iPhone SE (3rd gen)"
    if re.search(r"SE \(?(2020|2ND|2)\b", s) or s in {"SE2", "SE 2", "SE 2020"}:
        return "iPhone SE (2nd gen)"
    if re.search(r"\bXS MAX\b", s):
        return "iPhone XS Max"
    if re.search(r"\bXS\b", s):
        return "iPhone XS"
    if re.search(r"\bXR\b", s):
        return "iPhone XR"
    m = re.search(r"\b(1[1-8])\s*(PRO MAX|PRO|PLUS|AIR|MINI|E)?\b", s)
    if not m:
        m = re.search(r"\b(1[1-8])(E)\b", s)
        if not m:
            return None
        return f"iPhone {m.group(1)}e"
    series, kind = m.group(1), m.group(2) or ""
    if re.search(r"\bMINI\b", s):
        kind = "MINI"
    if re.search(r"\b" + series + r"E\b", s) or kind == "E":
        return f"iPhone {series}e"
    kind = {"PRO MAX": " Pro Max", "PRO": " Pro", "PLUS": " Plus", "AIR": " Air", "MINI": " Mini"}.get(kind, "")
    return f"iPhone {series}{kind}"


def sam_name(raw):
    s = str(raw).upper().replace("GALAZY", "GALAXY").replace("GALAXY", " ")
    s = s.replace("PLUS", "+").replace(" +", "+")
    s = re.sub(r"^(FOLD|FLIP)", r"Z \1", s.strip())
    s = re.sub(r"(FOLD|FLIP)(\d)", r"\1 \2", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = s.title().replace("Fe", "FE").replace("S10E", "S10e")
    return ("Galaxy " + s) if s else None


def sam_parts_name(raw):
    s = str(raw).upper().replace("UITRA", "ULTRA").replace("ULTAR", "ULTRA")
    s = s.replace("S26FE", "S26 FE").replace("SAMSUNG", " ")
    return sam_name(s)


def sam_ok(name):
    if not name:
        return False
    if "Fold" in name or "Flip" in name:
        return True
    m = re.search(r"(S|Note )(\d+)", name)
    return bool(m) and int(m.group(2)) >= 10


def ipad_key(raw):
    s = str(raw).upper().replace('"', " ").replace("INCH", " ")
    line = "Pro" if "PRO" in s and "A17" not in s else "Air" if "AIR" in s else "mini" if "MINI" in s else "iPad"
    size = next((z for z in ["12.9", "13", "11", "10.5", "9.7"] if re.search(r"(?<![\d.])" + re.escape(z) + r"(?![\d])", s)), "")
    chip = re.search(r"\b(M[2-5]|A16|A17)\b", s)
    gen = re.search(r"\(?(\d+)(?:ST|ND|RD|TH)? GEN\)?|GEN (\d)|(?:AIR|MINI) (\d)\b|IPAD (\d+)(?:TH)?\b", s)
    year = re.search(r"\b(2024|2025|2026)\b", s)
    c = chip.group(1) if chip else None
    if line == "Air" and c is None and year:
        c = {"2024": "M2", "2025": "M3", "2026": "M4"}.get(year.group(1))
    if line == "Air" and c is None and re.search(r"AIR (7|8)\b", s):
        c = {"7": "M3", "8": "M4"}[re.search(r"AIR (7|8)\b", s).group(1)]
    g = next((x for x in (gen.groups() if gen else []) if x), None)
    if line == "iPad" and (c == "A16" or re.search(r"\bA16\b", s) or "2025" in s and "IPAD 11" in s):
        c = c or "A16"
        g = None
        size = ""
    if line in ("Air", "iPad", "mini") and size in ("11", "13") and not c and line != "Air":
        size = ""
    if line == "mini":
        size = ""
    if line == "iPad" and g and int(g) == 11:
        g = None
    name = {"Pro": "iPad Pro", "Air": "iPad Air", "mini": "iPad mini", "iPad": "iPad"}[line]
    if size:
        name += f' {size}"'
    if c:
        name += f" ({'A17 Pro' if c == 'A17' else c})"
    elif g:
        name += f" ({g}{'st' if g == '1' else 'nd' if g == '2' else 'rd' if g == '3' else 'th'} gen)"
    return name


def ipad_parts_key(raw):
    s = str(raw).strip()
    up = s.upper().replace('"', " ").replace("  ", " ")
    aliases = {
        "IPAD11 (2025)": "iPad (A16)",
        "IPAD 11 (A16)": "iPad (A16)",
        "IPAD10 (2022)": "iPad (10th gen)",
        "IPAD 10": "iPad (10th gen)",
        "IPAD 9 (2021)": "iPad (9th gen)",
        "IPAD 9": "iPad (9th gen)",
        "MINI 7": "iPad mini (A17 Pro)",
        "MINI 6": "iPad mini (6th gen)",
        "MINI 5": "iPad mini (5th gen)",
        "AIR5 (2022)": "iPad Air (5th gen)",
        "AIR 5": "iPad Air (5th gen)",
        "AIR4 (2020)": "iPad Air (4th gen)",
        "AIR 4": "iPad Air (4th gen)",
        "AIR3 (2019)": "iPad Air (3rd gen)",
        "PRO 13 (8TH) 2025": 'iPad Pro 13" (M5)',
        'IPAD PRO 13" (M5)': 'iPad Pro 13" (M5)',
        "PRO 13 (7TH) 2024": 'iPad Pro 13" (M4)',
        'IPAD PRO 13" (7TH GEN)': 'iPad Pro 13" (M4)',
        "PRO 11(6TH)": 'iPad Pro 11" (M5)',
        "PRO 11(5TH)": 'iPad Pro 11" (M4)',
        "PRO 11(4TH)": 'iPad Pro 11" (4th gen)',
        "PRO 11(3RD)": 'iPad Pro 11" (3rd gen)',
        "PRO 11(2ND)": 'iPad Pro 11" (2nd gen)',
        "PRO 11(1ST)": 'iPad Pro 11" (1st gen)',
        'IPAD PRO 11" (M5)': 'iPad Pro 11" (M5)',
        'IPAD PRO 11" (5TH GEN)': 'iPad Pro 11" (M4)',
        'IPAD PRO 13" (7TH GEN)': 'iPad Pro 13" (M4)',
        "AIR8 13-INCH": 'iPad Air 13" (M4)',
        "AIR8 11-INCH": 'iPad Air 11" (M4)',
        "AIR7 13-INCH": 'iPad Air 13" (M3)',
        "AIR7 11-INCH": 'iPad Air 11" (M3)',
        "AIR6 13-INCH": 'iPad Air 13" (M2)',
        'AIR 13" (M2)': 'iPad Air 13" (M2)',
        "AIR6 11-INCH": 'iPad Air 11" (M2)',
        'AIR 11" (M2)': 'iPad Air 11" (M2)',
    }
    key = re.sub(r"\s+", " ", up).strip()
    if key in aliases:
        return aliases[key]
    name = ipad_key(s if re.search(r"IPAD|AIR|MINI|PRO", up) else "iPad " + s)
    if name in {"iPad", "iPad Air", "iPad Pro", 'iPad Pro 11"', 'iPad Pro 12.9"', 'iPad Pro 13"'}:
        return None
    return name if ipad_ok(name) else None


def parts_rec(back, grades):
    rec = {}
    if back:
        rec["back"] = back
    for g, p in grades.items():
        if p:
            rec[g] = p
    return rec if any(k in rec for k in ("AB", "C", "D", "DOA")) else None


def cracked_back_amt(text):
    m = re.search(r"CRACK(?:ED)?\s*BACK\s*-?\s*\$?\s*(\d+)", str(text), re.I)
    if m:
        return int(m.group(1))
    m = re.search(r"CB\s*-?\s*\$?\s*(\d+)", str(text), re.I)
    return int(m.group(1)) if m else None


def ipad_ok(name):
    if not name:
        return False
    if "mini" in name:
        m = re.search(r"\((\d)", name)
        return "A17" in name or (m and int(m.group(1)) >= 5)
    if name.startswith("iPad (") and "A16" not in name:
        m = re.search(r"\((\d+)", name)
        return bool(m) and int(m.group(1)) >= 9
    return not any(x in name for x in ['9.7"', '10.5"', '12.9" (1st', '12.9" (2nd'])


def empty_book(buyer):
    return {
        "buyer": buyer,
        "proven": BUYERS[buyer]["proven"],
        "iphone": {},
        "samsung": {},
        "ipad": {},
        "icloud": {},
        "parts_samsung": {},
        "parts_ipad": {},
        "notes": [],
        "skipped": [],
        "att_zero": set(),
        "no_att": set(),  # (model, storage) KNO3 rows marked NO ATT
        "kno3_att_ask": set(),  # used models where KNO3 asks on some AT&T phones
    }


def slot(table, model):
    return table.setdefault(model, {"st": [], "P": {}, "back": None, "lens": None, "batt_u": None, "batt_l": None, "batt_ask": False})


def put(table, model, storage, lock, grade, price):
    if price is None or not model or not storage or not grade:
        return
    s = slot(table, model)
    if storage not in s["st"]:
        s["st"].append(storage)
    g = s["P"].setdefault(storage, {}).setdefault(lock, {})
    if price > g.get(grade, 0):
        g[grade] = price


def put_min(table, model, storage, lock, grade, price):
    if price is None or not model or not storage or not grade:
        return
    s = slot(table, model)
    if storage not in s["st"]:
        s["st"].append(storage)
    g = s["P"].setdefault(storage, {}).setdefault(lock, {})
    g[grade] = price if g.get(grade) is None else min(g[grade], price)


def ded(table, model, key, val):
    if val is None or not model:
        return
    s = slot(table, model)
    s[key] = val if s[key] is None else max(s[key], val)


def parse_deduction_line(text):
    back = lens = None
    m = re.search(r"Crack(?:ed)? Back\s*[=:\-]?\s*-?\s*\$?\s*(\d+)", text, re.I)
    if m:
        back = int(m.group(1))
    m = re.search(r"Crack(?:ed)?(?:\s*Cam(?:era)?)?\s*Lens\s*[=:\-]?\s*-?\s*\$?\s*(\d+)", text, re.I)
    if m:
        lens = int(m.group(1))
    return back, lens


def parse_battery_line(text):
    if not re.search(r"battery|degraded", text, re.I):
        return None, None, False
    if re.search(r"battery[^|]{0,40}ASK|degraded[^|]{0,40}ASK|<\s*80[^|]{0,20}ASK", text, re.I) and not re.search(r"battery[^|]{0,40}-\$?\d+", text, re.I):
        return None, None, True
    u = l = None
    m = re.search(r"Unlocked\s*\(?-?\$?(\d+)", text, re.I)
    if m:
        u = int(m.group(1))
    m = re.search(r"(?:Carrier )?Locked\s*\(?-?\$?(\d+)", text, re.I)
    if m:
        l = int(m.group(1))
    m = re.search(r"(?:DEGRADED BATTERY|Degraded Battery|Battery Health(?:\s*<\s*80%)?(?:\s*/\s*Message)?)\s*=\s*-?\$?(\d+)", text, re.I)
    if m and u is None:
        u = l = int(m.group(1))
    return u, l, False


def apply_notes(table, model, back, lens, batt):
    if not model:
        return
    if back:
        ded(table, model, "back", back)
    if lens:
        ded(table, model, "lens", lens)
    if batt:
        bu, bl, ask = batt
        s = slot(table, model)
        if ask:
            s["batt_ask"] = True
        if bu:
            s["batt_u"] = bu
        if bl:
            s["batt_l"] = bl


# ---------- Device Buyers ----------
def parse_db(path):
    wb = load_workbook(path, data_only=True, read_only=True)
    book = empty_book("db")
    _db_iphones(rows_of(wb, "iPhones"), book)
    _db_samsung(rows_of(wb, "Samsung"), book)
    _db_ipads(rows_of(wb, "iPad"), book)
    _db_icloud(rows_of(wb, "iCloudParts Only"), book)
    wb.close()
    return book


def _db_iphones(rows, book):
    pending_back = pending_lens = None
    pending_batt = (None, None, False)
    last_model = None
    for row in rows:
        texts = [cell_str(v) for v in row]
        line = " | ".join(t for t in texts if t)
        b, l = parse_deduction_line(line)
        if b:
            pending_back = b
        if l:
            pending_lens = l
        batt = parse_battery_line(line)
        if any(batt):
            pending_batt = batt
            if last_model:
                apply_notes(book["iphone"], last_model, None, None, batt)
        model_cell = next((t for t in texts if re.search(r"^iPhone .+(Unlocked|Carrier Locked|AT&T Locked)$", t, re.I)), "")
        if not model_cell:
            continue
        m = re.match(r"^(iPhone .+?)\s+(\d+\s*(?:GB|TB))\s+(Unlocked|Carrier Locked|AT&T Locked)$", model_cell, re.I)
        if not m:
            continue
        model, st = iphone_name(m.group(1)), storage_norm(m.group(2))
        kind = m.group(3).upper()
        lock = "U" if kind == "UNLOCKED" else "ATT" if "AT&T" in kind else "L"
        if not model or model in {"iPhone X"}:
            continue
        apply_notes(book["iphone"], model, pending_back, pending_lens, pending_batt)
        last_model = model
        # Device Buyers iPhone prices sit in columns 5-13: Sealed, Open, HSO, A, B, B-/C+, C, D, DOA
        grades = ["S", "O", None, "A", "B", "BC", "C", "D", "DOA"]
        aligned = [money(row[c] if c < len(row) else None) for c in range(5, 14)]
        if lock == "ATT" and not any(aligned):
            book["att_zero"].add((model, st))
            continue
        for g, p in zip(grades, aligned):
            if g:
                put(book["iphone"], model, st, lock, g, p)


def _db_samsung(rows, book):
    cur = None
    for row in rows:
        name = cell_str(row[0]) if row else ""
        lock_cell = cell_str(row[1]) if len(row) > 1 else ""
        if name and re.match(r"^(Galaxy|Galazy)", name, re.I) and lock_cell.lower().startswith("unlocked"):
            cur = sam_name(name)
            if not sam_ok(cur):
                cur = None
                continue
            for g, col in zip(["S", "O", "A", "B", "BC", "C", "D", "DOA"], range(2, 10)):
                put(book["samsung"], cur, "*", "U", g, money(row[col] if col < len(row) else None))
            continue
        if cur and lock_cell.lower().startswith("carrier"):
            for g, col in zip(["S", "O", "A", "B", "BC", "C", "D", "DOA"], range(2, 10)):
                p = money(row[col] if col < len(row) else None)
                if p is not None:
                    put_min(book["samsung"], cur, "*", "L", g, p)


def _db_ipads(rows, book):
    cur = None
    use = False
    for row in rows:
        label = cell_str(row[0]) if row else ""
        if label and re.search(r"iPad|mini", label, re.I) and label.lower() != "model":
            wifi = bool(re.search(r"wifi", label, re.I))
            unlocked = bool(re.search(r"unlocked", label, re.I)) and not wifi
            verizon = bool(re.search(r"verizon|cellular", label, re.I)) and not wifi
            plain = not wifi and not unlocked and not verizon and not re.search(r"locked", label, re.I)
            use = wifi or plain
            cur = ipad_key(re.sub(r"\s+(Unlocked|WiFi|Wifi|Verizon Locked).*$", "", label, flags=re.I)) if use else None
            if cur and not ipad_ok(cur):
                cur = None
        if not cur or not use:
            continue
        sts = storages_in(cell_str(row[1]) if len(row) > 1 else "")
        if not sts:
            continue
        for st in sts:
            for g, col in zip(["S", "O", "A", "B", "BC", "C", "D", "DOA"], range(2, 10)):
                put(book["ipad"], cur, st, "U", g, money(row[col] if col < len(row) else None))


def _db_icloud(rows, book):
    section = "iphone"
    for row in rows:
        label = cell_str(row[0]) if row else ""
        up = label.upper()
        if up.startswith("IPADS"):
            section = "ipad"
            continue
        if "APPLE WATCH" in up:
            section = "watch"
            continue
        if section == "iphone":
            m = re.match(r"^((?:iPhone|IPhone|I11)\s*.+?)\s*\(Cracked Back", label, re.I)
            if not m:
                if label.upper().startswith("XS"):
                    m = re.match(r"^(XS(?: MAX)?)\s*\(Cracked Back", label, re.I)
            if m:
                raw = m.group(1)
                if raw.upper().startswith("I11"):
                    raw = "iPhone 11" + raw[3:]
                elif raw.upper().startswith("XS"):
                    raw = "iPhone " + raw
                model = iphone_name(raw)
                rec = parts_rec(cracked_back_amt(label), {g: money(v) for g, v in zip(["AB", "C", "D", "DOA"], row[1:5])})
                if model and rec and model not in TOO_OLD_PARTS:
                    book["icloud"][model] = rec
        sam_label = cell_str(row[8]) if len(row) > 8 else ""
        if sam_label and not sam_label.lower().startswith("model") and re.search(r"Fold|Flip|S2\d|Samsung", sam_label, re.I):
            name = sam_parts_name(sam_label)
            rec = parts_rec(cracked_back_amt(cell_str(row[9]) if len(row) > 9 else ""), {
                "AB": money(row[10] if len(row) > 10 else None),
                "C": money(row[11] if len(row) > 11 else None),
                "D": money(row[12] if len(row) > 12 else None),
            })
            if name and sam_ok(name) and rec:
                book["parts_samsung"][name] = rec
        if section == "ipad" and label and not up.startswith("IPAD") or (section == "ipad" and label):
            name = ipad_parts_key(label)
            rec = parts_rec(None, {g: money(v) for g, v in zip(["AB", "C", "D", "DOA"], row[1:5])})
            if name and rec:
                book["parts_ipad"][name] = rec


# ---------- BestDealPhones ----------
def parse_bdp(path):
    wb = load_workbook(path, data_only=True, read_only=True)
    book = empty_book("bdp")
    used = "-USED iPhone-" if "-USED iPhone-" in wb.sheetnames else find_sheet(wb, "USED iPhone")
    new = "-NEW iPhone-" if "-NEW iPhone-" in wb.sheetnames else find_sheet(wb, "NEW iPhone")
    _bdp_used(rows_of(wb, used), book)
    _bdp_new(rows_of(wb, new), book)
    _bdp_samsung(rows_of(wb, "Samsung"), book)
    _bdp_ipads(rows_of(wb, "USED IPAD"), book)
    _bdp_parts(rows_of(wb, "For Parts"), book)
    book["notes"].append("BestDealPhones For Parts: iPhone 14 Pro Max and older only; restored to Hello screen; 2.9% PayPal fee.")
    wb.close()
    book["notes"].append("BestDealPhones sheet marked valid through 12/18/26; PayPal upfront carries a 2.9% fee.")
    book["notes"].append("BestDealPhones -NEW iPhone-: FLEX = LOCK; AT&T sealed = open-box price.")
    return book


def _bdp_header_map(row):
    mapping = {}
    for i, v in enumerate(row):
        t = cell_str(v).upper()
        if not t:
            continue
        if "HSO" in t or t in {"A", "A+", "A / HSO"}:
            mapping[i] = "A"
        elif t in {"B+ / B", "B+/B", "B", "B+"}:
            mapping[i] = "B"
        elif t in {"B-", "B−"}:
            mapping[i] = "BC"
        elif t == "C":
            mapping[i] = "C"
        elif t == "D":
            mapping[i] = "D"
        elif t == "DOA":
            mapping[i] = "DOA"
    return mapping


def _bdp_used(rows, book):
    cur = None
    lock = None
    colmap = {}
    pending_back = pending_lens = None
    pending_batt = (None, None, False)
    for row in rows:
        texts = [cell_str(v) for v in row]
        line = " ".join(t for t in texts if t)
        if re.search(r"USED IPHONE", line, re.I):
            raw = re.sub(r"USED IPHONE", " ", line, flags=re.I)
            cur = "iPhone Duo" if "DUO" in line.upper() else iphone_name(raw)
            lock = None
            colmap = {}
            continue
        if not cur:
            continue
        b, l = parse_deduction_line(line)
        if b:
            pending_back = b
        if l:
            pending_lens = l
        batt = parse_battery_line(line)
        if any(batt):
            pending_batt = batt
        apply_notes(book["iphone"], cur, pending_back, pending_lens, pending_batt)
        if any("HSO" in t.upper() or t.upper() == "DOA" for t in texts) and any("B" == t.upper() or "B+" in t.upper() or "HSO" in t.upper() for t in texts):
            lock = "U" if lock is None else "L"
            colmap = _bdp_header_map(row)
            continue
        st = next((storage_norm(t) for t in texts if re.fullmatch(r"\d+\s*(GB|TB)", t, re.I)), None)
        if not st or lock is None or not colmap:
            continue
        for i, g in colmap.items():
            if i < len(row):
                put(book["iphone"], cur, st, lock, g, money(row[i]))


def _bdp_new(rows, book):
    cur = None
    lock = "U"
    att_open = False
    for row in rows:
        texts = [cell_str(v) for v in row]
        line = " ".join(t for t in texts if t)
        if re.search(r"NEW IPHONE", line, re.I):
            raw = re.sub(r"NEW IPHONE|FLEX = LOCK", " ", line, flags=re.I)
            cur = "iPhone Duo" if "DUO" in line.upper() else iphone_name(raw)
            lock = "U"
            att_open = "FLEX = LOCK" in line.upper()
            continue
        if not cur:
            continue
        if "FLEX = LOCK" in line.upper():
            att_open = True
        if any(t.upper().startswith("LOCK CARRIER") for t in texts):
            lock = "L"
        if "AT&T = OPEN BOX PRICE" in line.upper() or "ATT = OPEN BOX PRICE" in line.upper():
            att_open = True
        st = next((storage_norm(t) for t in texts if re.fullmatch(r"\d+\s*(GB|TB)", t, re.I)), None)
        if not st:
            continue
        idx = next(i for i, v in enumerate(row) if storage_norm(cell_str(v)) == st)
        vals = [money(v) for v in row[idx + 1 :]]
        nums = [v for v in vals if v]
        sealed = nums[0] if nums else None
        opened = nums[1] if len(nums) > 1 else None
        # AT&T sealed phones are paid at the open-box price, and the site does
        # not ask which carrier, so a general locked sealed quote cannot use
        # the higher sealed locked cell.
        if lock == "L" and att_open and opened:
            sealed = opened if sealed is None else min(sealed, opened)
        if sealed:
            put(book["iphone"], cur, st, lock, "S", sealed)
        if opened:
            put(book["iphone"], cur, st, lock, "O", opened)


def _bdp_samsung(rows, book):
    cur = None
    for row in rows:
        texts = [cell_str(v) for v in row]
        header = next((t for t in texts if re.match(r"^(GALAXY |Z )", t, re.I)), "")
        if header and any("NEW" in t.upper() for t in texts):
            cur = sam_name(header)
            cur = cur if sam_ok(cur) else None
            continue
        if not cur:
            continue
        lock_cell = next((t for t in texts if t.upper() in {"UNLOCKED", "LOCK CARRIER"}), "")
        if not lock_cell:
            continue
        lock = "U" if lock_cell.upper() == "UNLOCKED" else "L"
        idx = texts.index(lock_cell)
        vals = [money(v) for v in row[idx + 1 :]]
        for g, p in zip(["S", "O", "A", "B", "BC", "C", "D"], vals):
            put(book["samsung"], cur, "*", lock, g, p)


def bdp_parts_ok(model):
    if not model or model in TOO_OLD_PARTS:
        return False
    if model.startswith("iPhone 14") or model.startswith("iPhone 13") or model.startswith("iPhone 12") or model.startswith("iPhone 11"):
        return True
    return model in {"iPhone XR", "iPhone XS", "iPhone XS Max", "iPhone SE (2nd gen)", "iPhone SE (3rd gen)"}


def _bdp_parts(rows, book):
    for row in rows:
        label = cell_str(row[0]) if row else ""
        if not re.match(r"^IPHONE ", label, re.I):
            continue
        model = iphone_name(label)
        if not bdp_parts_ok(model):
            continue
        rec = parts_rec(cracked_back_amt(cell_str(row[1]) if len(row) > 1 else ""), {
            "AB": money(row[2] if len(row) > 2 else None),
            "C": money(row[3] if len(row) > 3 else None),
            "D": money(row[4] if len(row) > 4 else None),
            "DOA": money(row[5] if len(row) > 5 else None),
        })
        if rec:
            book["icloud"][model] = rec


def _bdp_ipads(rows, book):
    cur = None
    for row in rows:
        texts = [cell_str(v) for v in row]
        header = next((t for t in texts if t.upper().startswith("IPAD ")), "")
        if header and any(t.upper() == "A" for t in texts):
            cur = ipad_key(header)
            cur = cur if ipad_ok(cur) else None
            continue
        if not cur:
            continue
        wifi = next((t for t in texts if re.match(r"WIFI\s*-", t, re.I)), "")
        if not wifi:
            continue
        st = storage_norm(wifi)
        idx = texts.index(wifi)
        for g, p in zip(["A", "B", "BC", "C", "D", "DOA"], [money(v) for v in row[idx + 1 :]]):
            put(book["ipad"], cur, st, "U", g, p)


# ---------- Mercury ----------
def parse_mercury(path):
    wb = load_workbook(path, data_only=True, read_only=True)
    book = empty_book("mercury")
    book["skipped"].append("DTS / medical-supply tab ignored")
    _merc_iphones(rows_of(wb, "iPhones"), book)
    _merc_samsung(rows_of(wb, "Samsung"), book)
    _merc_ipads(rows_of(wb, "iPad"), book)
    parts = rows_of(wb, "Parts Only")
    if any("not taking icloud" in cell_str(v).lower() for row in parts for v in row):
        book["notes"].append("Mercury is not taking iCloud-locked items.")
        book["skipped"].append("Mercury iCloud iPhones ignored; Parts Only used for Samsung Knox Guard/Demo only")
    _merc_parts_samsung(parts, book)
    book["notes"].append("Mercury T-Mobile-specific locked rows are not used for general Carrier Locked.")
    wb.close()
    return book


def _merc_iphones(rows, book):
    pending_back = pending_lens = None
    pending_batt = (None, None, False)
    last_lock = "U"
    last_model = None
    for row in rows:
        texts = [cell_str(v) for v in row]
        line = " | ".join(t for t in texts if t)
        b, l = parse_deduction_line(line)
        if b:
            pending_back = b
        if l:
            pending_lens = l
        batt = parse_battery_line(line)
        if any(batt):
            pending_batt = batt
        model_cell = cell_str(row[1]) if len(row) > 1 else ""
        if not model_cell or model_cell.lower() == "model":
            continue
        raw = re.sub(r"(\d+)G\b", r"\1GB", model_cell)
        raw = re.sub(r"\b1T\b", "1TB", raw)
        raw = re.sub(r"\b2T\b", "2TB", raw)
        if not storage_norm(raw) or not iphone_name(raw):
            continue
        model, st = iphone_name(raw), storage_norm(raw)
        hint = " ".join(texts).upper()
        if "AT&T" in hint:
            lock = "ATT"
        elif "T-MOBILE" in hint or "TMOBILE" in hint:
            lock = "TMO"  # T-Mobile-only; never used for general Carrier Locked
        elif "CARRIER LOCK" in hint:
            lock = "L"
        elif "UNLOCKED" in hint:
            lock = "U"
        else:
            lock = last_lock
        last_lock, last_model = lock, model
        apply_notes(book["iphone"], model, pending_back, pending_lens, pending_batt)
        # columns: 3 S, 4 O, 5 A+, 6 B+, 7 B, 8 B-, 9 C, 10 D, 11 DOA
        vals = {g: money(row[c] if c < len(row) else None) for g, c in
                [("S", 3), ("O", 4), ("A", 5), ("B+", 6), ("B", 7), ("BC", 8), ("C", 9), ("D", 10), ("DOA", 11)]}
        bplus, b = vals["B+"], vals["B"]
        grade_b = min(x for x in (bplus, b) if x) if (bplus or b) else None
        mapped = {"S": vals["S"], "O": vals["O"], "A": vals["A"], "B": grade_b, "BC": vals["BC"], "C": vals["C"], "D": vals["D"], "DOA": vals["DOA"]}
        if lock == "TMO":
            continue
        if lock == "ATT" and not any(mapped.values()):
            book["att_zero"].add((model, st))
            continue
        for g, p in mapped.items():
            put(book["iphone"], model, st, lock, g, p)


def _merc_parts_samsung(rows, book):
    for row in rows:
        label = cell_str(row[0]) if row else ""
        if not label or label.lower().startswith("samsung parts") or "grade" in label.lower():
            continue
        if not re.search(r"Fold|Flip|S2\d|Samsung", label, re.I):
            continue
        name = sam_parts_name(label)
        rec = parts_rec(cracked_back_amt(cell_str(row[1]) if len(row) > 1 else ""), {
            "AB": money(row[2] if len(row) > 2 else None),
            "C": money(row[3] if len(row) > 3 else None),
            "D": money(row[4] if len(row) > 4 else None),
        })
        if name and sam_ok(name) and rec:
            book["parts_samsung"][name] = rec


def _merc_samsung(rows, book):
    cur = None
    for row in rows:
        texts = [cell_str(v) for v in row]
        name = cell_str(row[0]) if row else ""
        if name and re.match(r"^(S\d|Z |Galaxy|Note|S26|S25|S24|S23|S22|S21|S20)", name, re.I) and not any(t.lower() in {"unlocked", "carrier locked"} for t in texts):
            cur = sam_name(name if re.match(r"^(Galaxy|Z )", name, re.I) else name)
            cur = cur if sam_ok(cur) else None
            continue
        if not cur:
            continue
        lock_cell = next((t for t in texts if t.lower() in {"unlocked", "carrier locked"}), "")
        if not lock_cell:
            continue
        lock = "U" if lock_cell.lower() == "unlocked" else "L"
        idx = texts.index(lock_cell)
        for g, p in zip(["S", "A", "B", "BC", "C", "D", "DOA"], [money(v) for v in row[idx + 1 :]]):
            put(book["samsung"], cur, "*", lock, g, p)


def _merc_ipads(rows, book):
    cur = None
    for row in rows:
        texts = [cell_str(v) for v in row]
        header = cell_str(row[0]) if row else ""
        if header and re.search(r"IPAD|MINI", header, re.I) and any("GRADE A" in t.upper() or t.upper() == "SEALED" for t in texts):
            cur = ipad_key(header)
            cur = cur if ipad_ok(cur) else None
            continue
        if not cur:
            continue
        wifi = next((t for t in texts if re.search(r"WI-?FI", t, re.I)), "")
        if not wifi:
            continue
        st = storage_norm(wifi)
        idx = next(i for i, v in enumerate(row) if cell_str(v) == wifi)
        vals = [money(v) for v in row[idx + 1 :]]
        # Sealed, Open, A, B+, B, C, D, DOA
        grades_vals = list(zip(["S", "O", "A", "B+", "B", "C", "D", "DOA"], vals))
        bplus = b = None
        for g, p in grades_vals:
            if g == "B+":
                bplus = p
            elif g == "B":
                b = p
            else:
                put(book["ipad"], cur, st, "U", g, p)
        grade_b = min(x for x in (bplus, b) if x) if (bplus or b) else None
        put(book["ipad"], cur, st, "U", "B", grade_b)


# ---------- KNO3 ----------
def parse_kno3(path):
    wb = load_workbook(path, data_only=True, read_only=True)
    book = empty_book("kno3")
    _kno3_used(rows_of(wb, "Used iPhones"), book)
    _kno3_new(rows_of(wb, "New Phones"), book)
    _kno3_samsung(rows_of(wb, "Samsung"), book)
    _kno3_ipads(rows_of(wb, "Used iPads"), book)
    parts = "PartsIC" if "PartsIC" in wb.sheetnames else find_sheet(wb, "Parts/IC", "PartsIC")
    _kno3_icloud(rows_of(wb, parts), book)
    wb.close()
    book["notes"].append("KNO3 New Phones rows marked NO ATT cannot price general Carrier Locked.")
    book["notes"].append("KNO3 PartsIC Activation Locked prices require clean status, no lost mode, restored.")
    if book["no_att"]:
        book["skipped"].append("KNO3 NO ATT locked rows excluded from general Carrier Locked: " + ", ".join(sorted(f"{m} {s}" for m, s in book["no_att"])))
    if book["kno3_att_ask"]:
        book["skipped"].append("KNO3 used locked rows with AT&T ASK excluded from general Carrier Locked: " + ", ".join(sorted(book["kno3_att_ask"])))
    return book


def _kno3_used(rows, book):
    cur = None
    lock = None
    pending_back = pending_lens = None
    for row in rows:
        texts = [cell_str(v) for v in row]
        line = " | ".join(t for t in texts if t)
        head = next((t for t in texts if re.match(r"^iPhone ", t)), "")
        if head and "Carrier" not in head and "Grade" not in line:
            cur = iphone_name(head)
            lock = None
            continue
        b, l = parse_deduction_line(line)
        if b:
            pending_back = b
        if l:
            pending_lens = l
        apply_notes(book["iphone"], cur, pending_back, pending_lens, (None, None, bool(re.search(r"battery|<\s*80", line, re.I))))
        if re.search(r"Att Non Active or Active under 30 Days, Please Ask", line, re.I) and cur:
            book["kno3_att_ask"].add(cur)
        carrier = next((t for t in texts if t.lower() in {"unlocked", "locked"}), "")
        if carrier:
            lock = "U" if carrier.lower() == "unlocked" else "L"
        if not cur or not lock:
            continue
        # Used AT&T phones that are inactive or newly activated are ASK, so those
        # locked rows cannot price a general Carrier Locked quote.
        write_lock = "NOATT" if lock == "L" and cur in book["kno3_att_ask"] else lock
        st = next((storage_norm(t) for t in texts if re.fullmatch(r"\d+\s*(GB|TB)", t, re.I)), None)
        if not st:
            continue
        idx = next(i for i, v in enumerate(row) if storage_norm(cell_str(v)) == st)
        for g, p in zip(["A", "B", "BC", "C", "D", "DOA"], [money(v) for v in row[idx + 1 :]]):
            put(book["iphone"], cur, st, write_lock, g, p)


def _kno3_new(rows, book):
    cur = None
    lock = None
    for row in rows:
        texts = [cell_str(v) for v in row]
        head = next((t for t in texts if re.match(r"^iPhone ", t)), "")
        if head and "Carrier" not in " ".join(texts):
            cur = iphone_name(head)
            lock = None
            continue
        carrier = next((t for t in texts if t.lower() in {"unlocked", "locked", "no att"}), "")
        if carrier:
            cl = carrier.lower()
            lock = "U" if cl == "unlocked" else "NOATT" if cl == "no att" else "L"
        if not cur or not lock:
            continue
        st = next((storage_norm(t) for t in texts if re.fullmatch(r"\d+\s*(GB|TB)", t, re.I)), None)
        if not st:
            continue
        idx = next(i for i, v in enumerate(row) if storage_norm(cell_str(v)) == st)
        sealed, opened = [money(v) for v in row[idx + 1 : idx + 3]] if len(row) > idx + 1 else (None, None)
        # New AT&T phones are activated and paid at open-box if they activate.
        if lock == "L" and opened:
            sealed = opened if sealed is None else min(sealed, opened)
        put(book["iphone"], cur, st, lock, "S", sealed)
        put(book["iphone"], cur, st, lock, "O", opened)
        if lock == "NOATT":
            book["no_att"].add((cur, st))


def _kno3_icloud(rows, book):
    section = "iphone"
    for row in rows:
        texts = [cell_str(v) for v in row]
        label = next((t for t in texts if t), "")
        if label.upper().startswith("IPADS"):
            section = "ipad"
            continue
        if "APPLE WATCH" in label.upper():
            section = "watch"
            continue
        if section == "iphone":
            phone = next((t for t in texts if re.search(r"iPhone", t, re.I) and "Cracked Back" in t), "")
            if not phone or "2020/2022" in phone:
                continue
            m = re.match(r"^((?:iPhone|IPhone)\s+.+?)\s*\(Cracked Back", phone, re.I)
            if not m:
                continue
            model = iphone_name(m.group(1).replace("17E", "17e").replace("16E", "16e"))
            idx = texts.index(phone)
            rec = parts_rec(cracked_back_amt(phone), {g: money(v) for g, v in zip(["AB", "C", "D", "DOA"], row[idx + 1 : idx + 5])})
            if model and rec and model not in TOO_OLD_PARTS:
                book["icloud"][model] = rec
        elif section == "ipad":
            pad = next((t for t in texts if re.search(r"iPad|Air |Mini ", t, re.I)), "")
            if not pad:
                continue
            name = ipad_parts_key(pad)
            idx = texts.index(pad)
            rec = parts_rec(None, {g: money(v) for g, v in zip(["AB", "C", "D", "DOA"], row[idx + 1 : idx + 5])})
            if name and rec:
                book["parts_ipad"][name] = rec


def _kno3_samsung(rows, book):
    cur = None
    for row in rows:
        texts = [cell_str(v) for v in row]
        name = next((t for t in texts if re.search(r"Galaxy|Galazy", t, re.I)), "")
        lock_cell = next((t for t in texts if re.match(r"^(Unlocked|Carrier Locked)", t, re.I)), "")
        if name and lock_cell.lower().startswith("unlocked"):
            cur = sam_name(name)
            cur = cur if sam_ok(cur) else None
            if not cur:
                continue
            idx = texts.index(lock_cell)
            for g, p in zip(["S", "A", "B", "C", "D"], [money(v) for v in row[idx + 1 :]]):
                put(book["samsung"], cur, "*", "U", g, p)
            continue
        if cur and lock_cell.lower().startswith("carrier"):
            idx = texts.index(lock_cell)
            for g, p in zip(["S", "A", "B", "C", "D"], [money(v) for v in row[idx + 1 :]]):
                put(book["samsung"], cur, "*", "L", g, p)


def _kno3_ipads(rows, book):
    for row in rows:
        texts = [cell_str(v) for v in row]
        label = next((t for t in texts if re.search(r"iPad", t, re.I) and storage_norm(t)), "")
        if not label:
            continue
        name, st = ipad_key(label), storage_norm(label)
        if not ipad_ok(name) or not st:
            continue
        idx = next(i for i, v in enumerate(row) if cell_str(v) == label)
        for g, p in zip(["A", "B", "C", "D", "DOA"], [money(v) for v in row[idx + 1 :]]):
            put(book["ipad"], name, st, "U", g, p)


# ---------- Cash for iPhones GR ----------
def parse_cfgr(path):
    wb = load_workbook(path, data_only=True, read_only=True)
    book = empty_book("cfgr")
    book["notes"].append("Cash for iPhones GR workbook has no iPhone 15-18 rows; Master Used still shows Atlas Mobile / September delivery text.")
    _cfgr_used(rows_of(wb, "Master Used"), book)
    _cfgr_new(rows_of(wb, "iPhone NEW"), book)
    wb.close()
    return book


def _cfgr_used(rows, book):
    for row in rows:
        label = next((cell_str(v) for v in row if re.match(r"^iPhone .+(Unlocked|Carrier Locked)$", cell_str(v))), "")
        if not label:
            continue
        m = re.match(r"^(iPhone .+?)\s+(\d+\s*(?:GB|TB))\s+(Unlocked|Carrier Locked)$", label)
        if not m:
            continue
        model, st = iphone_name(m.group(1)), storage_norm(m.group(2))
        lock = "U" if m.group(3) == "Unlocked" else "L"
        idx = next(i for i, v in enumerate(row) if cell_str(v) == label)
        for g, p in zip(["O", "A", "B", "C", "D", "DOA"], [money(v) for v in row[idx + 1 :]]):
            put(book["iphone"], model, st, lock, g, p)


def _cfgr_new(rows, book):
    cur = lock = None
    for row in rows:
        texts = [cell_str(v) for v in row]
        header = next((t for t in texts if re.match(r"^iPhone ", t) and "Storage" not in t), "")
        if header:
            cur = iphone_name(header)
        carrier = next((t for t in texts if t in {"Unlocked", "Carrier Locked", "Verizon Locked"}), "")
        if carrier:
            lock = "U" if carrier == "Unlocked" else "L"
        if not cur or not lock:
            continue
        st = next((storage_norm(t) for t in texts if re.fullmatch(r"\d+\s*(GB|TB)", t, re.I)), None)
        if not st:
            continue
        idx = next(i for i, v in enumerate(row) if storage_norm(cell_str(v)) == st)
        nums = [money(v) for v in row[idx + 1 :] if money(v)]
        if nums:
            put(book["iphone"], cur, st, lock, "S", nums[0])
        if len(nums) > 1:
            put(book["iphone"], cur, st, lock, "O", nums[1])


def load_all(paths):
    parsers = {"db": parse_db, "bdp": parse_bdp, "mercury": parse_mercury, "kno3": parse_kno3, "cfgr": parse_cfgr}
    return {k: parsers[k](paths[k]) for k in parsers}
