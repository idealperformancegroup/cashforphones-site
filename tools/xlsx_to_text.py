"""Turn a buyer price sheet saved as .xlsx (e.g. the BestDealPhones copy in Drive) into the text format build_prices.py reads.

Usage: python3 tools/xlsx_to_text.py <sheet.xlsx> <out.txt>   (needs openpyxl)
"""
import sys, csv, io, openpyxl
wb = openpyxl.load_workbook(sys.argv[1], data_only=True, read_only=True)
out = open(sys.argv[2], "w", encoding="utf-8")
def cell(v):
    if v is None: return ""
    if isinstance(v, float) and v.is_integer(): v = int(v)
    if isinstance(v, (int, float)) and not isinstance(v, bool): return "$" + str(v)  # money cells look like the Drive text export
    return str(v)
for ws in wb.worksheets:
    out.write(f"# {ws.title}\n")
    for row in ws.iter_rows(values_only=True):
        vals = [cell(v) for v in row]
        while vals and vals[-1] == "": vals.pop()
        if not vals: continue
        b = io.StringIO(); csv.writer(b, lineterminator="").writerow(vals); out.write(b.getvalue() + "\n")
