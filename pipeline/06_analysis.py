"""Phenology analysis: which plants are flowering earlier over time, and is temperature/rainfall the reason?
Inputs: data/brochures.json (after 05_taxonomy), data/climate/canberra_daily.csv
Output: site/data/analysis.json
"""
import os, json, csv, datetime, collections, math
import numpy as np
from scipy import stats
import statsmodels.api as sm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = json.load(open(os.path.join(ROOT, "data", "brochures.json")))
MIN_SEASONS, MIN_SPAN, MAX_GAP, TEMP_WINDOW, LONG_DAYS = 8, 10, 28, 60, 150
MIN_YEAR_N = 30        # species-seasons needed for a year to appear in the garden-wide index
SERIES_SWITCH = 2017   # first full season of the Friends' "Flowers, Fruit & Foliage" leaflets (Aug 2016 on)

# ---------------- climate ----------------
clim = {}
for r in csv.DictReader(open(os.path.join(ROOT, "data", "climate", "canberra_daily.csv"))):
    d = datetime.date.fromisoformat(r["date"])
    tmax, tmin = r["tmax"], r["tmin"]
    clim[d] = dict(tmean=(float(tmax) + float(tmin)) / 2 if tmax and tmin else None,
                   tmax=float(tmax) if tmax else None, tmin=float(tmin) if tmin else None,
                   rain=float(r["rain"]) if r["rain"] else None)


def window_mean(end, days, var="tmean"):
    vals = [clim.get(end - datetime.timedelta(i), {}).get(var) for i in range(1, days + 1)]
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if len(vals) > days * 0.8 else None


def window_sum(end, days, var="rain"):
    vals = [clim.get(end - datetime.timedelta(i), {}).get(var) for i in range(1, days + 1)]
    vals = [v for v in vals if v is not None]
    return sum(vals) if len(vals) > days * 0.8 else None


def ols(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    r = stats.linregress(x, y)
    return dict(slope=r.slope, intercept=r.intercept, p=r.pvalue, r=r.rvalue, se=r.stderr, n=len(x))


def bh(pvals):
    p = np.asarray(pvals, float)
    n = len(p)
    order = np.argsort(p)
    q = np.empty(n)
    prev = 1.0
    for rank, i in reversed(list(enumerate(order, 1))):
        prev = min(prev, p[i] * n / rank)
        q[i] = prev
    return q


REF = datetime.date(2001, 1, 1)  # non-leap reference year for labels


def dos_label(dos, start):
    doy = (dos + start) % 365
    return (REF + datetime.timedelta(int(round(doy)))).strftime("%d %b").lstrip("0")


# ---------------- observations ----------------
all_dates = sorted({datetime.date.fromisoformat(r["date"]) for r in D})


def doy0(d):  # 0..364 (Dec 31 of leap years folded to 364)
    return min((d - datetime.date(d.year, 1, 1)).days, 364)


obs = collections.defaultdict(list)
meta = {}
for r in D:
    d = datetime.date.fromisoformat(r["date"])
    for p in r["plants"]:
        k = p.get("analysis_key")
        if not k or p["phase"] != "flowering":
            continue
        obs[k].append(d)
        m = meta.setdefault(k, dict(family=p.get("family"), kind="cultivar" if p["cultivar"] else "species",
                                    vernacular=None, common=collections.Counter(), names_as_written=collections.Counter()))
        if p.get("vernacular"):
            m["vernacular"] = p["vernacular"]
        if p.get("common_name"):
            m["common"][p["common_name"]] += 1
        m["names_as_written"][p["name"]] += 1


def season_start(doys):
    h = np.zeros(365)
    for x in doys:
        h[x] += 1
    k = np.ones(61)
    sm_ = np.convolve(np.concatenate([h[-30:], h, h[:30]]), k, "valid")  # circular 61-day window
    mn = sm_.min()
    idx = np.where(sm_ == mn)[0]
    # middle of the longest run of minimal days
    runs, cur = [], [idx[0]]
    for a, b in zip(idx, idx[1:]):
        if b == a + 1:
            cur.append(b)
        else:
            runs.append(cur); cur = [b]
    runs.append(cur)
    best = max(runs, key=len)
    return int(best[len(best) // 2])


def season_of(d, start, off=0):
    """(season label, day-of-season). Seasons run from the plant's quietest day; `off` relabels a season by the
    calendar year in which the plant typically flowers (so an April record is never shown under the previous year)."""
    dy = doy0(d)
    sy = d.year if dy >= start else d.year - 1
    return sy + off, (dy - start) % 365


def label_offset(start, dates):
    """1 if the plant's typical flowering falls in the calendar year after its season starts."""
    med = float(np.median([(doy0(d) - start) % 365 for d in dates]))
    return 1 if start + med >= 365 else 0


def seasons_for(dates, start, sample_dates, off=0):
    """Per season-year metrics, with a coverage check against the brochure calendar."""
    by = collections.defaultdict(list)
    real = collections.defaultdict(list)
    for d in dates:
        sy, dos = season_of(d, start, off)
        by[sy].append(dos); real[sy].append(d)
    firsts = [min(v) for v in by.values()]
    lasts = [max(v) for v in by.values()]
    lo, hi = max(0, np.percentile(firsts, 10) - 30), min(364, np.percentile(lasts, 90) + 15)
    samp = collections.defaultdict(list)
    for d in sample_dates:
        sy, dos = season_of(d, start, off)
        samp[sy].append(dos)
    out = []
    for sy in sorted(by):
        s = sorted(x for x in samp.get(sy, []) if lo <= x <= hi)
        if not s:
            continue
        gaps = [s[0] - lo] + [b - a for a, b in zip(s, s[1:])] + [hi - s[-1]]
        covered = max(gaps) <= MAX_GAP
        v = sorted(by[sy])
        out.append(dict(season=sy, first=v[0], mean=float(np.mean(v)), last=v[-1], n=len(v), covered=covered,
                        max_gap=int(max(gaps)), first_date=min(real[sy]).isoformat(), last_date=max(real[sy]).isoformat()))
    return out, (lo, hi)


def analyse(sample_dates, year_max=None, keep=None, min_seasons=None, min_span=None):
    ms, mspan = min_seasons or MIN_SEASONS, min_span or MIN_SPAN
    sample_set = set(sample_dates)
    res = {}
    for k, dates in obs.items():
        dates = [d for d in dates if d in sample_set and (year_max is None or d.year <= year_max)]
        if len(dates) < ms:
            continue
        start = season_start([doy0(d) for d in dates])
        off = label_offset(start, dates)
        ss, win = seasons_for(dates, start, sample_dates, off)
        ok = [s for s in ss if s["covered"]]
        if len(ok) < ms or ok[-1]["season"] - ok[0]["season"] < mspan:
            continue
        yrs = [s["season"] for s in ok]
        f = ols(yrs, [s["first"] for s in ok])
        mn = ols(yrs, [s["mean"] for s in ok])
        ts = stats.theilslopes([s["first"] for s in ok], yrs)
        res[k] = dict(start=start, off=off, seasons=ss, window=win, first=f, mean=mn, theil_first=float(ts.slope))
    return res


main = analyse(all_dates)
weekly = analyse([d for d in all_dates if d.year <= 2013])
# thin 1997-2013 to fortnightly to match the post-2014 sampling rate
thin = [d for i, d in enumerate(all_dates) if d.year >= 2014 or i % 2 == 0]
thinned = analyse(thin)

keys = sorted(main)
SPREAD, LONG = {}, {}
for k in keys:
    dos = [season_of(d, main[k]["start"])[1] for d in obs[k]]
    SPREAD[k] = int(np.percentile(dos, 90) - np.percentile(dos, 10))
    LONG[k] = SPREAD[k] > LONG_DAYS
q_first = bh([main[k]["first"]["p"] for k in keys])
q_mean = bh([main[k]["mean"]["p"] for k in keys])

CAUTION_MIN = 10    # only shifts of at least this many days per decade are checked
CAUTION_YEARS = 10  # large shifts from fewer well-covered years than this are marked
CAUTION_RATIO = 0.5  # flag a plant if its first appearance moved less than half as far as its mid-flowering date
# ---------------- temperature linkage ----------------
species_out, pooled_rows = [], []
for i, k in enumerate(keys):
    a = main[k]
    ok = [s for s in a["seasons"] if s["covered"]]
    mean_first = float(np.mean([s["first"] for s in ok]))
    mean_mean = float(np.mean([s["mean"] for s in ok]))
    typical_onset_doy = int(round(a["start"] + mean_first)) % 365
    rows = []
    for s in a["seasons"]:
        # climatological onset date in that season-year
        onset = datetime.date(s["season"] - a["off"], 1, 1) + datetime.timedelta(a["start"] + int(round(mean_first)))
        t = window_mean(onset, TEMP_WINDOW)
        rn = window_sum(onset, 90)
        s["temp_window"] = round(t, 2) if t is not None else None
        s["rain_90d"] = round(rn, 1) if rn is not None else None
        s["first_label"] = datetime.date.fromisoformat(s["first_date"]).strftime("%-d %b %Y")
        s["last_label"] = datetime.date.fromisoformat(s["last_date"]).strftime("%-d %b %Y")
        if s["covered"] and t is not None:
            rows.append(s)
    sens = None
    if len(rows) >= MIN_SEASONS:
        tm = np.mean([r["temp_window"] for r in rows])
        rm = np.mean([r["rain_90d"] for r in rows if r["rain_90d"] is not None])
        sens = ols([r["temp_window"] - tm for r in rows], [r["first"] - mean_first for r in rows])
        for r in rows:
            pooled_rows.append(dict(key=k, year=r["season"], anom_first=r["first"] - mean_first,
                                    anom_mean=r["mean"] - mean_mean, temp_anom=r["temp_window"] - tm,
                                    rain_anom=(r["rain_90d"] - rm) if r["rain_90d"] is not None else None))
    # all individual mentions as (season, dos) for the raster plot
    pts = sorted({(*season_of(d, a["start"], a["off"]), d.isoformat()) for d in obs[k]})
    m = meta[k]
    common = m["vernacular"] or (m["common"].most_common(1)[0][0] if m["common"] else None)
    rob = {lab: (res[k]["first"]["slope"] * 10 if k in res else None) for lab, res in
           [("weekly_only", weekly), ("thinned_fortnightly", thinned)]}
    # caution flags for single-plant trends (see facts.py, "Some plant shifts need caution")
    sm_, sf_, th_ = a["mean"]["slope"] * 10, a["first"]["slope"] * 10, rob["thinned_fortnightly"]
    caution = []
    if abs(sm_) < CAUTION_MIN:
        pass                         # small shifts: start and middle differing is within the noise
    elif sf_ * sm_ <= 0 or abs(sf_) < CAUTION_RATIO * abs(sm_):
        caution.append("start")      # the start barely moved: the shift comes from later mentions dropping out
    if abs(sm_) >= CAUTION_MIN and th_ is not None and th_ * sm_ < 0:
        caution.append("thinned")    # reverses when weekly years are thinned to fortnightly
    if abs(sm_) >= CAUTION_MIN and len(ok) < CAUTION_YEARS:
        caution.append("few_years")  # a large shift resting on only a few well-covered years
    species_out.append(dict(
        caution=caution,
        key=k, kind=m["kind"], family=m["family"], common=common,
        names_as_written=[n for n, _ in m["names_as_written"].most_common(6)],
        n_mentions=len(obs[k]), n_seasons=len(ok), first_season=ok[0]["season"], last_season=ok[-1]["season"],
        season_start=a["start"], season_start_label=dos_label(0, a["start"]),
        typical_onset=dos_label(mean_first, a["start"]), typical_onset_doy=typical_onset_doy,
        typical_centroid=dos_label(mean_mean, a["start"]),
        slope_first=a["first"]["slope"] * 10, p_first=a["first"]["p"], q_first=float(q_first[i]), r_first=a["first"]["r"],
        slope_mean=a["mean"]["slope"] * 10, slope_mean_se=a["mean"]["se"] * 10, p_mean=a["mean"]["p"], q_mean=float(q_mean[i]),
        theil_first=a["theil_first"] * 10,
        flower_span=int(np.median([s["last"] - s["first"] + 1 for s in ok])),
        spread=SPREAD[k], long_flowering=LONG[k],
        temp_sens=(sens["slope"] if sens else None), temp_sens_p=(sens["p"] if sens else None),
        robustness=rob, seasons=a["seasons"], points=[[s_, d_, iso] for s_, d_, iso in pts], window=a["window"]))

# ---------------- pooled (community) models ----------------
def pooled(rows, y, xs):
    rows = [r for r in rows if all(r[x] is not None for x in xs)]
    X = sm.add_constant(np.array([[r[x] for x in xs] for r in rows], float))
    Y = np.array([r[y] for r in rows], float)
    # two-way clustering: species (repeated seasons) and year (shared weather, volunteer, route)
    groups = np.column_stack([[keys.index(r["key"]) for r in rows], [r["year"] for r in rows]])
    fit = sm.OLS(Y, X).fit(cov_type="cluster", cov_kwds={"groups": groups})
    return {name: dict(coef=float(fit.params[j + 1]), se=float(fit.bse[j + 1]), p=float(fit.pvalues[j + 1]),
                       lo=float(fit.conf_int()[j + 1][0]), hi=float(fit.conf_int()[j + 1][1])) for j, name in enumerate(xs)} | {"n": len(rows), "r2": float(fit.rsquared)}


community = dict(
    trend_first=pooled(pooled_rows, "anom_first", ["year"]),
    trend_mean=pooled(pooled_rows, "anom_mean", ["year"]),
    temp_first=pooled(pooled_rows, "anom_first", ["temp_anom"]),
    temp_rain_first=pooled(pooled_rows, "anom_first", ["temp_anom", "rain_anom"]),
    temp_rain_year_first=pooled(pooled_rows, "anom_first", ["temp_anom", "rain_anom", "year"]),
)
# temperature trend in the species-specific pre-onset windows
community["window_temp_trend"] = pooled(pooled_rows, "temp_anom", ["year"])
tt = community["window_temp_trend"]["year"]["coef"]
sens_ = community["temp_first"]["temp_anom"]["coef"]
obs_tr = community["trend_first"]["year"]["coef"]
community["attribution"] = dict(observed_days_per_decade=obs_tr * 10, temp_trend_c_per_decade=tt * 10,
                                 sensitivity_days_per_c=sens_, expected_from_temp_days_per_decade=sens_ * tt * 10,
                                 share_explained=(sens_ * tt / obs_tr) if obs_tr else None)

# yearly mean anomaly series (community index)
by_year = collections.defaultdict(list)
for r in pooled_rows:
    by_year[r["year"]].append(r)
community["yearly"] = [dict(year=y, n=len(v), anom_first=float(np.mean([r["anom_first"] for r in v])),
                            anom_first_se=float(np.std([r["anom_first"] for r in v], ddof=1) / math.sqrt(len(v))) if len(v) > 1 else None,
                            anom_mean=float(np.mean([r["anom_mean"] for r in v])),
                            temp_anom=float(np.mean([r["temp_anom"] for r in v])))
                       for y, v in sorted(by_year.items())]

# robustness of the pooled trend
def pooled_trend(res, short_only=False):
    """Garden-wide trend (days/decade) for first appearance and for mid-flowering date, SEs clustered by species and year."""
    if short_only:
        res = {k: a for k, a in res.items() if not LONG[k]}
    rows = []
    for k, a in res.items():
        ok = [s for s in a["seasons"] if s["covered"]]
        mf, mm = np.mean([s["first"] for s in ok]), np.mean([s["mean"] for s in ok])
        rows += [dict(key=k, year=s["season"], a=s["first"] - mf, m=s["mean"] - mm) for s in ok]
    ks = sorted(res)
    X = sm.add_constant(np.array([r["year"] for r in rows], float))
    g2 = np.column_stack([[ks.index(r["key"]) for r in rows], [r["year"] for r in rows]])
    out = dict(n_species=len(res), n_obs=len(rows))
    for lab, col in (("", "a"), ("mean_", "m")):
        fit = sm.OLS(np.array([r[col] for r in rows]), X).fit(cov_type="cluster", cov_kwds={"groups": g2})
        out.update({lab + "days_per_decade": float(fit.params[1] * 10), lab + "lo": float(fit.conf_int()[1][0] * 10),
                    lab + "hi": float(fit.conf_int()[1][1] * 10), lab + "p": float(fit.pvalues[1])})
    return out


stable = analyse([d for d in all_dates if 2003 <= d.year <= 2013])
iftw_only = analyse([d for d in all_dates if d <= datetime.date(2016, 8, 31)], min_seasons=6, min_span=7)
fff_only = analyse([d for d in all_dates if d > datetime.date(2016, 8, 31)], min_seasons=6, min_span=7)
community["robustness"] = dict(all_years=pooled_trend(main), weekly_1997_2013=pooled_trend(weekly),
                               thinned_fortnightly=pooled_trend(thinned), stable_effort_2003_2013=pooled_trend(stable),
                               short_season_only=pooled_trend(main, True),
                               iftw_1997_2016=pooled_trend(iftw_only), friends_2016_now=pooled_trend(fff_only))
# did anything jump when the leaflet series (and its writers) changed? trend + step at the switch
for r in pooled_rows:
    r["friends_series"] = 1.0 if r["year"] >= SERIES_SWITCH else 0.0
community["series_step"] = pooled(pooled_rows, "anom_first", ["year", "friends_series"])
community["series_step_mean"] = pooled(pooled_rows, "anom_mean", ["year", "friends_series"])
community["temp_mean"] = pooled(pooled_rows, "anom_mean", ["temp_anom"])
community["temp_rain_year_mean"] = pooled(pooled_rows, "anom_mean", ["temp_anom", "rain_anom", "year"])

# temperature window sensitivity: mean temp over N days before each species' climatological onset
win_sens = []
for W in (30, 60, 90, 120, 180):
    rows = []
    for k in keys:
        a = main[k]
        ok = [s for s in a["seasons"] if s["covered"]]
        mf = np.mean([s["first"] for s in ok])
        tmp = []
        for s in ok:
            onset = datetime.date(s["season"] - a["off"], 1, 1) + datetime.timedelta(a["start"] + int(round(mf)))
            t = window_mean(onset, W)
            if t is not None:
                tmp.append((s, t))
        if len(tmp) < MIN_SEASONS:
            continue
        tm = np.mean([t for _, t in tmp])
        mm = np.mean([s["mean"] for s in ok])
        rows += [dict(key=k, year=s["season"], anom_first=s["first"] - mf, anom_mean=s["mean"] - mm, temp_anom=t - tm, rain_anom=0) for s, t in tmp]
    r1 = pooled(rows, "anom_first", ["temp_anom"])
    r1m = pooled(rows, "anom_mean", ["temp_anom"])
    r2 = pooled(rows, "temp_anom", ["year"])
    win_sens.append(dict(window=W, sens=r1["temp_anom"]["coef"], lo=r1["temp_anom"]["lo"], hi=r1["temp_anom"]["hi"],
                         p=r1["temp_anom"]["p"], warming_per_decade=r2["year"]["coef"] * 10,
                         sens_mean=r1m["temp_anom"]["coef"], lo_mean=r1m["temp_anom"]["lo"], hi_mean=r1m["temp_anom"]["hi"], p_mean=r1m["temp_anom"]["p"]))
community["window_sensitivity"] = win_sens

# ---------------- climate summaries ----------------
LAST_FULL = max(d.year for d in clim if d.month == 12 and d.day == 31 and clim[d].get("tmean") is not None)
years = range(1990, LAST_FULL + 2)
climate = []
for y in years:
    def mean_months(ms, var, yy=y):
        v = [c[var] for d, c in clim.items() if d.year == yy and d.month in ms and c.get(var) is not None]
        return round(float(np.mean(v)), 2) if v else None

    def sum_months(ms, yy=y):
        v = [c["rain"] for d, c in clim.items() if d.year == yy and d.month in ms and c.get("rain") is not None]
        return round(float(np.sum(v)), 1) if v else None
    climate.append(dict(year=y, annual=mean_months(range(1, 13), "tmean"), winter=mean_months([6, 7, 8], "tmean"),
                        spring=mean_months([9, 10, 11], "tmean"), summer=mean_months([12, 1, 2], "tmean"),
                        autumn=mean_months([3, 4, 5], "tmean"), tmax_annual=mean_months(range(1, 13), "tmax"),
                        tmin_annual=mean_months(range(1, 13), "tmin"), rain_annual=sum_months(range(1, 13)),
                        rain_winter_spring=sum_months(range(6, 12))))
c9716 = [c for c in climate if 1997 <= c["year"] <= LAST_FULL]
# year-level correlation: community onset index vs seasonal climate of the same year
yi = {y["year"]: y for y in community["yearly"]}
cy = {c["year"]: c for c in climate}
community["year_corr"] = {}
for v in ["annual", "winter", "spring", "rain_annual", "rain_winter_spring"]:
    ys = [y for y in yi if y in cy and cy[y][v] is not None and yi[y]["n"] >= MIN_YEAR_N]
    r = stats.pearsonr([cy[y][v] for y in ys], [yi[y]["anom_first"] for y in ys])
    community["year_corr"][v] = dict(r=float(r[0]), p=float(r[1]), n=len(ys))
# detrended: does a warmer-than-trend year flower earlier than trend?
ys = [y for y in yi if y in cy and yi[y]["n"] >= MIN_YEAR_N]
def detr(v):
    v = np.asarray(v, float); b = np.polyfit(ys, v, 1); return v - np.polyval(b, ys)
for v in ["winter", "spring", "rain_winter_spring"]:
    r = stats.pearsonr(detr([cy[y][v] for y in ys]), detr([yi[y]["anom_first"] for y in ys]))
    community["year_corr"][v + "_detrended"] = dict(r=float(r[0]), p=float(r[1]), n=len(ys))
community["year_corr_mean"] = {}
for v in ["annual", "winter", "spring", "rain_annual", "rain_winter_spring"]:
    r = stats.pearsonr([cy[y][v] for y in ys], [yi[y]["anom_mean"] for y in ys])
    community["year_corr_mean"][v] = dict(r=float(r[0]), p=float(r[1]), n=len(ys))
    r = stats.pearsonr(detr([cy[y][v] for y in ys]), detr([yi[y]["anom_mean"] for y in ys]))
    community["year_corr_mean"][v + "_detrended"] = dict(r=float(r[0]), p=float(r[1]), n=len(ys))
climate_trends = {v: ols([c["year"] for c in c9716], [c[v] for c in c9716]) for v in ["annual", "winter", "spring", "summer", "autumn", "tmax_annual", "tmin_annual", "rain_annual"]}
climate_trends = {k: dict(per_decade=v["slope"] * 10, p=v["p"]) for k, v in climate_trends.items()}

# ---------------- do families (and genera) shift together?
# Wild species with a defined season (long-flowering taxa excluded, as in the species histogram).
FAM_MIN, GEN_MIN = 3, 5
fam_sp = collections.defaultdict(list)
for s_ in species_out:
    if s_["kind"] == "species" and s_["family"] and not s_["long_flowering"]:
        fam_sp[s_["family"]].append(s_)
fam_sp = {f: v for f, v in fam_sp.items() if len(v) >= FAM_MIN}
families = []
for f, v in fam_sp.items():
    x = np.array([s_["slope_mean"] for s_ in v]); n = len(x)
    ci = stats.t.ppf(.975, n - 1) * x.std(ddof=1) / math.sqrt(n)
    families.append(dict(family=f, n=n, mean_slope=float(x.mean()), lo=float(x.mean() - ci), hi=float(x.mean() + ci),
                         median=float(np.median(x)), sd=float(x.std(ddof=1)), n_earlier=int((x < 0).sum()),
                         p=float(stats.ttest_1samp(x, 0).pvalue),
                         species=[dict(key=s_["key"], common=s_["common"], slope=s_["slope_mean"], se=s_["slope_mean_se"]) for s_ in v]))
families.sort(key=lambda r: r["mean_slope"])
for r, q in zip(families, bh([r["p"] for r in families])):
    r["q"] = float(q)
groups = [np.array([s_["slope_mean"] for s_ in v]) for v in fam_sp.values()]
allx = np.concatenate(groups); lab = np.concatenate([[i] * len(g) for i, g in enumerate(groups)])


def between_ss(x, l):
    gm = x.mean()
    return sum(len(x[l == i]) * (x[l == i].mean() - gm) ** 2 for i in np.unique(l))


obs_b = between_ss(allx, lab); rng = np.random.default_rng(1)
perm_p = float(np.mean([between_ss(allx, rng.permutation(lab)) >= obs_b for _ in range(20000)]))
k_, N_ = len(groups), len(allx)
n0 = (N_ - sum(len(g) ** 2 for g in groups) / N_) / (k_ - 1)
msb, msw = obs_b / (k_ - 1), sum(((g - g.mean()) ** 2).sum() for g in groups) / (N_ - k_)
within_sd = float(np.sqrt(msw)); noise_se = float(np.sqrt(np.mean([s_["slope_mean_se"] ** 2 for v in fam_sp.values() for s_ in v])))
gen_sp = collections.defaultdict(list)
for v in fam_sp.values():
    for s_ in v:
        gen_sp[s_["key"].split()[0]].append(s_["slope_mean"])
genera = sorted([dict(genus=g, n=len(x), mean_slope=float(np.mean(x)), sd=float(np.std(x, ddof=1)), n_earlier=int(sum(v < 0 for v in x)))
                 for g, x in gen_sp.items() if len(x) >= GEN_MIN], key=lambda r: r["mean_slope"])
family_test = dict(n_species=int(N_), n_families=k_, min_species=FAM_MIN,
                   anova_p=float(stats.f_oneway(*groups).pvalue), kruskal_p=float(stats.kruskal(*groups).pvalue),
                   permutation_p=perm_p, share_between=float(obs_b / ((allx - allx.mean()) ** 2).sum()),
                   icc=float(max(0.0, (msb - msw) / (msb + (n0 - 1) * msw))),
                   within_sd=within_sd, noise_se=noise_se, true_sd=float(np.sqrt(max(0.0, within_sd ** 2 - noise_se ** 2))),
                   overall_mean=float(allx.mean()),
                   genus_min=GEN_MIN, genus_kruskal_p=float(stats.kruskal(*[np.array(gen_sp[g["genus"]]) for g in genera]).pvalue))

# sampling effort per year
effort = collections.Counter(datetime.date.fromisoformat(r["date"]).year for r in D)
plants_per = collections.defaultdict(list)
for r in D:
    plants_per[r["year"]].append(r["n_plants"])
effort_out = [dict(year=y, brochures=effort[y], mean_plants=float(np.mean(plants_per[y]))) for y in sorted(effort)]

splice = json.load(open(os.path.join(ROOT, "data", "climate", "splice_check.json")))
out = dict(climate_splice=dict(acorn_end=splice["acorn_end"], era5_end=splice["era5_end"],
                               r_tmax=splice["tmax"]["monthly_anomaly_r"], r_tmin=splice["tmin"]["monthly_anomaly_r"]),
           series_counts={k: sum(1 for r in D if r.get("series") == k) for k in ("IFTW", "FFF")},
           generated=datetime.datetime.now().isoformat(timespec="seconds"),
           last_full_year=LAST_FULL, series_switch=SERIES_SWITCH, params=dict(min_year_n=MIN_YEAR_N, long_days=LONG_DAYS, min_seasons=MIN_SEASONS, min_span=MIN_SPAN, max_gap=MAX_GAP, temp_window=TEMP_WINDOW, caution_ratio=CAUTION_RATIO, caution_min=CAUTION_MIN, caution_years=CAUTION_YEARS),
           n_brochures=len(D), n_keys_total=len(obs), species=species_out, community=community,
           climate=climate, climate_trends=climate_trends, families=families, family_test=family_test, genera=genera, effort=effort_out)
os.makedirs(os.path.join(ROOT, "site", "data"), exist_ok=True)
json.dump(out, open(os.path.join(ROOT, "site", "data", "analysis.json"), "w"), separators=(",", ":"),
          default=lambda o: float(o) if isinstance(o, (np.floating,)) else int(o) if isinstance(o, np.integer) else bool(o) if isinstance(o, np.bool_) else str(o))

# console summary
sp = [s for s in species_out]
print(len(sp), "taxa analysed (", sum(s['kind'] == 'species' for s in sp), "species,", sum(s['kind'] == 'cultivar' for s in sp), "cultivars )")
print("earlier (slope<0):", sum(s["slope_first"] < 0 for s in sp), " p<0.05 earlier:", sum(s["slope_first"] < 0 and s["p_first"] < .05 for s in sp),
      " p<0.05 later:", sum(s["slope_first"] > 0 and s["p_first"] < .05 for s in sp), " q<0.1:", sum(s["q_first"] < .1 for s in sp))
for k, v in community.items():
    if k not in ("yearly",):  # noqa
        print(k, json.dumps(v, default=float)[:400])
print("climate trends", json.dumps(climate_trends, default=float))
print("families", families[:5], families[-3:])
