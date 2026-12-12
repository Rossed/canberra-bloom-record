"""Read the 1974-81 weekly flowering records (volunteer cards, later transcribed to a spreadsheet) into
data/1970s/weekly_records.json, with each plant's name matched to the Atlas of Living Australia.

The spreadsheet itself is not kept in the repository; put it at data/1970s/original.xlsx to rebuild.
Each year sheet has 48 week columns (4 per month): N not flowering, B in bud, F flowering, D dead, R removed.
"""
import os, re, json, sys, urllib.request, urllib.parse
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "data", "1970s", "original.xlsx")
OUT = os.path.join(ROOT, "data", "1970s", "weekly_records.json")
CACHE = os.path.join(ROOT, "data", "1970s", "ala_cache_1970s.json")
if not os.path.exists(SRC):
    print("1970s spreadsheet not present; keeping", os.path.relpath(OUT, ROOT))
    sys.exit(0)
import openpyxl
wb = openpyxl.load_workbook(SRC)
P = wb["Plant"]
plants = {}
for r in range(4, P.max_row + 1):
    v = [P.cell(r, c).value for c in range(1, 15)]
    if any(x is not None for x in v):
        plants[r] = v
weeks = {}
for ws in wb:
    if not ws.title.strip().isdigit():
        continue
    y = int(ws.title)
    for r in range(4, ws.max_row + 1):
        for c in range(7, 7 + 48):
            v = ws.cell(r, c).value
            if v is not None and str(v).strip():
                weeks.setdefault(r, ["."] * 384)[(y - 1974) * 48 + c - 7] = str(v).strip().upper()[0]
main = json.load(open(os.path.join(ROOT, "data", "ala_cache.json")))
cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}

def ala(q):
    if q in main: return main[q]
    if q not in cache:
        url = "https://api.ala.org.au/namematching/api/searchByClassification?kingdom=Plantae&scientificName=" + urllib.parse.quote(q)
        try: cache[q] = json.load(urllib.request.urlopen(url, timeout=30))
        except Exception: return {}
    return cache[q]

out = []
for r, v in plants.items():
    g, s, rank, infra, note = v[5], v[6], v[7], v[8], str(v[13] or "")
    rec = dict(row=r, genus=g, species=s, rank=rank, infra=infra, weeks="".join(weeks.get(r, ["."] * 384)),
               year_assumed="assumed to be from 1974" in note, key=None, family=None)
    # same rule as the leaflets: genus and a plain species name must both be recorded; hybrids left out
    if g and s and re.fullmatch(r"[a-z][a-z\-]+", str(s)) and "hybrid" not in str(s):
        x = ala(f"{g} {s}")
        if x.get("success") and (x.get("family") or "").endswith("aceae"):
            k = x["species"] if x.get("rank") not in ("genus", "family") and x.get("matchType") != "higherMatch" and x.get("species") else f"{g} {s}"
            rec["key"] = k + (f" '{infra}'" if rank == "c" else "")
            rec["family"] = x.get("family")
    out.append(rec)
json.dump(cache, open(CACHE, "w"))
json.dump(out, open(OUT, "w"), indent=0)
print("1970s plants", len(out), "named", sum(1 for x in out if x["key"]))
