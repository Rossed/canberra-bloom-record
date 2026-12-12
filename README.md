# Canberra Bloom Record

Extraction + phenology analysis of the Australian National Botanic Gardens flower-walk leaflets, 1997 to today:
- ANBG "In Flower This Week" archive: 899 web pages, Apr 1997 – Aug 2016
- Friends of the ANBG "Flowers, Fruit & Foliage": 248 PDFs, Aug 2016 – now (listed at friendsanbg.org.au and the older mirror at more.id.au; dead links recovered from the Wayback Machine)

- `data/raw/` – every brochure HTML (847 from anbg.gov.au, 52 recovered from the Wayback Machine; see `data/wayback_recovered.json`)
- `data/brochures.json` – full extraction (plants, sections, colours, stage, context, ALA taxonomy, flags)
- `data/ala_cache.json` – Atlas of Living Australia name-matching responses
- `data/fff/` – Friends leaflet indexes, download log (PDFs themselves are not committed; `09_fff_download.py` fetches them)
- `data/extract_iftw.json`, `data/extract_fff.json` – raw extractions; `05_taxonomy.py` merges them into `data/brochures.json`
- `data/climate/` – BOM ACORN-SAT v2.6 Canberra (070351) Tmax/Tmin via BOM anon FTP (to Dec 2024), then ERA5 bias-corrected per month (see `splice_check.json`); ERA5 rainfall via Open-Meteo
- `pipeline/01…07` – numbered steps; `./run_all.sh` rebuilds everything
- `site/report/canberra-bloom-record.pdf` – shareable PDF report, rebuilt by `pipeline/11_report.py` (fonts in `data/fonts/`, SIL OFL)
- `site/` – static website (page 1 extraction validation, page 2 analysis). `python3 -m http.server 8765 --directory site`

Live site: https://rossed.github.io/canberra-bloom-record/

Note: `data/raw/` (original ANBG HTML) and `data/fff/pdf/` (Friends PDFs) are not committed; the download scripts fetch them.
Credits: leaflets © Australian National Botanic Gardens and Friends of the ANBG volunteers; 1974–81 weekly records brought together by Dr John Busby; taxonomy from ALA; temperature BOM ACORN-SAT; rainfall ERA5 via Open-Meteo.

## Plant groups (trees, shrubs, herbs)
`data/plant_groups.json` holds each analysed plant's group: suggested from AusTraits 8.0.0 growth-form descriptions
(CC BY 4.0, https://doi.org/10.5281/zenodo.24543275), then checked by reviewers in a spreadsheet. To apply reviewed
copies (several reviewers' files can be given; disagreements are printed):

    python3 pipeline/group_reviews.py review1.xlsx review2.xlsx
    python3 pipeline/14_groups_1970s.py && python3 pipeline/11_report.py && python3 pipeline/facts.py

## The 1974–81 weekly records
Volunteers' weekly flowering cards, brought together by Dr John Busby (N not flowering, B bud, F flowering, D dead, R removed), later transcribed to a
spreadsheet. `data/1970s/weekly_records.json` is the parsed, name-matched form; `13_1970s_records.py` rebuilds it if the
spreadsheet is placed at `data/1970s/original.xlsx` (not committed). `14_groups_1970s.py` writes `site/data/groups.json`
and `site/data/history.json`. Blank weeks are ambiguous, so a strict reading (main) and a blank = not flowering reading
are both reported.

## Checking accuracy
The site's **3 · Check accuracy** page lets a reviewer mark a stratified random sample (one brochure per year) against the originals and review ALA name changes. Put exported result files in `validation/`, then:

    python3 pipeline/08_apply_validation.py   # prints precision / recall / name accuracy with 95% CIs, writes data/name_overrides.json
    python3 pipeline/05_taxonomy.py && python3 pipeline/06_analysis.py && python3 pipeline/07_site_data.py

## Record-selection rule
A record is used only if the leaflet prints BOTH the genus in full and the species name. Cultivars printed without a
species, genus-only names ("sp."), abbreviated genera ("H. suaveolens"), hybrids and names the Atlas of Living
Australia doesn't recognise are kept for display but excluded from analysis; each record carries its reason
(`excluded` in data/brochures.json). Every other assumption, with counts, is generated in `pipeline/facts.py`
(`assumptions`) and shown identically on the Findings page and in section 9 of the report.
Ferns, conifers and cycads (no flowers) are excluded; misspelt genera that ALA doesn't recognise are corrected to the
closest genus printed correctly elsewhere in the leaflets (`05_taxonomy.py`).

## Keeping the website and report consistent
Headline figures and the plain-language summary sentences are defined once in `pipeline/facts.py`.
The website reads them from `site/data/facts.json`, and the PDF report imports them directly.
`pipeline/12_check_consistency.py` renders every site page in headless Chrome, reads the PDF, and fails if
any shared figure or sentence is missing somewhere it should appear, if retired wording reappears, or if a page
shows broken values. It runs at the end of `run_all.sh` and before every GitHub Pages deploy.

When changing a result or its wording: change it in `facts.py` (or the analysis behind it), rebuild with
`./run_all.sh`, and add any newly retired phrasing to `FORBIDDEN` in the check.
