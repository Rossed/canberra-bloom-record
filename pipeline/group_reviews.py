"""Combine reviewed copies of the plant-group checklist into data/plant_groups.json.

Usage: python3 pipeline/group_reviews.py reviewer1.xlsx [reviewer2.xlsx ...]
Each copy is the "plant-groups-to-check.xlsx" sheet "Plants": column D is the group suggested from AusTraits
growth-form descriptions, column E the reviewer's correction. Where reviewers disagree, the disagreement is
printed and the first file's answer is kept until resolved.
"""
import os, sys, json, openpyxl
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RENAME = {"Grass tree": "Rosette tree", "Rosette shrub?": "Rosette tree", "Not a flowering plant": None}
out, seen = {}, {}
for path in sys.argv[1:]:
    ws = openpyxl.load_workbook(path)["Plants"]
    for r in ws.iter_rows(min_row=2, values_only=True):
        if not r[0]:
            continue
        given = RENAME.get(r[3], r[3]); fix = RENAME.get(r[4].strip(), r[4].strip()) if r[4] else None
        if fix and r[0] in seen and seen[r[0]] != fix:
            print(f"DISAGREE {r[0]}: {seen[r[0]]} vs {fix} ({os.path.basename(path)})")
        if fix and r[0] not in seen:
            seen[r[0]] = fix
        out.setdefault(r[0], dict(group=given, suggested=given, reviewed=False, described=r[8], height_m=r[9]))
        if r[0] in seen:
            out[r[0]].update(group=seen[r[0]], reviewed=True)
json.dump(out, open(os.path.join(ROOT, "data", "plant_groups.json"), "w"), indent=0, ensure_ascii=False)
print({g: sum(1 for v in out.values() if v["group"] == g) for g in sorted({str(v["group"]) for v in out.values()})})
