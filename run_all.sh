#!/bin/sh
# Rebuild everything from scratch (downloads are cached in data/).
set -e
cd "$(dirname "$0")"
python3 pipeline/01_download.py
python3 pipeline/02_recover_wayback.py
python3 pipeline/03_climate.py
python3 pipeline/04_extract.py
python3 pipeline/09_fff_download.py
python3 pipeline/10_fff_extract.py
python3 pipeline/05_taxonomy.py
python3 pipeline/06_analysis.py
python3 pipeline/13_1970s_records.py   # 1974-81 weekly records (needs data/1970s/original.xlsx to rebuild)
python3 pipeline/14_groups_1970s.py     # trees/shrubs/herbs and the 1970s comparison
python3 pipeline/07_site_data.py
[ -n "$(ls validation/*.json 2>/dev/null)" ] && python3 pipeline/08_apply_validation.py || true
python3 pipeline/11_report.py
python3 pipeline/facts.py > /dev/null      # shared figures for the website (after the report, so its page count is known)
python3 pipeline/12_check_consistency.py  # website and report must agree; stops here if not
echo "Done. Serve with: python3 -m http.server 8765 --directory site"
