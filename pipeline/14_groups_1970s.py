"""Two follow-on analyses, written to site/data/groups.json and site/data/history.json.

1. Trees, shrubs and herbs: the leaflet trend and warmth response for each plant group in
   data/plant_groups.json (groups suggested from AusTraits growth-form descriptions, checked by a reviewer).
2. Back to the 1970s: weekly flowering records kept by Gardens volunteers in 1974-81
   (data/1970s/weekly_records.json, from 13_1970s_records.py) compared with the leaflets.

Blank cells in the 1970s sheets are a mix of "not looked at" and "looked at, not flowering", so two readings
are reported: "strict" (main) counts a flowering spell only if a not-flowering or bud entry is recorded within
two weeks before it and a not-flowering, bud or removed entry within two weeks after; "blank = not flowering"
treats blanks as not flowering except in weeks when almost nothing was recorded anywhere in the Gardens.
"""
import os, json, csv, math, datetime, calendar, collections
import numpy as np, statsmodels.api as sm
from scipy import stats

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = json.load(open(os.path.join(ROOT, "site", "data", "analysis.json")))
S = {s["key"]: s for s in A["species"]}
rs = np.random.default_rng(0)
r1 = lambda x: round(float(x), 1)


def ci_cluster(y, X, groups, i):
    m = sm.OLS(np.asarray(y, float), X).fit(cov_type="cluster", cov_kwds=dict(groups=groups))
    lo, hi = m.conf_int()[i]
    return dict(est=r1(m.params[i]), lo=r1(lo), hi=r1(hi), p=round(float(m.pvalues[i]), 3))


# ---------------------------------------------------------------- 1. plant groups (leaflets)
PG = json.load(open(os.path.join(ROOT, "data", "plant_groups.json")))
GROUPS = ["Tree", "Tree or shrub", "Shrub", "Herb", "Orchid", "Climber", "Rosette tree", "Grass or mat-rush", "Not classified"]
MIN_GROUP = 20      # fewer plants than this: shown, but no group figure claimed


def rows(sp):
    """Each plant-season as a deviation from that plant's own average (date, and 60-day pre-flowering warmth)."""
    out = []
    for s in sp:
        v = [x for x in s["seasons"] if x["covered"] and x["temp_window"] is not None]
        m = np.mean([x["mean"] for x in v]); t = np.mean([x["temp_window"] for x in v])
        out += [(s["key"], x["season"], x["mean"] - m, x["temp_window"] - t) for x in v]
    return out


def fit(R_, what, flag=None):
    ks = sorted({r[0] for r in R_}); ix = {k: i for i, k in enumerate(ks)}
    cl = np.array([(ix[r[0]], r[1]) for r in R_])
    y = np.array([r[2] for r in R_])
    z = np.array([(r[1] - 2011) / 10 if what == "year" else r[3] for r in R_])
    if flag is None:
        return ci_cluster(y, sm.add_constant(z), cl, 1)
    d = np.array([flag(r[0]) for r in R_], float)
    return ci_cluster(y, np.column_stack([np.ones(len(z)), z, d, d * z]), cl, 3)


grp = lambda k: (PG.get(k) or {}).get("group")
missing = [k for k in S if k not in PG]
assert not missing, f"plants with no group in data/plant_groups.json: {missing}"
G_OUT = dict(groups=[], comparisons={}, n_reviewed=sum(1 for k in S if PG[k]["reviewed"]),
             n_changed=sum(1 for k in S if PG[k]["group"] != PG[k]["suggested"]), n_plants=len(S), min_group=MIN_GROUP)
for g in GROUPS:
    q = [s for s in A["species"] if grp(s["key"]) == g]
    qs = [s for s in q if not s["long_flowering"]]
    e = dict(group=g, n=len(q), n_short=len(qs), plants=sorted(s["key"] for s in q))
    if len(q) >= 4:
        R_ = rows(q); e.update(trend=fit(R_, "year"), per_degree=fit(R_, "temp"), n_seasons=len(R_))
    if len(qs) >= 4:
        R_ = rows(qs); e.update(trend_short=fit(R_, "year"), per_degree_short=fit(R_, "temp"))
    e["enough"] = len(q) >= MIN_GROUP
    G_OUT["groups"].append(e)
for a, b in (("Tree", "Shrub"), ("Herb", "Shrub"), ("Tree", "Herb")):
    R_ = rows([s for s in A["species"] if grp(s["key"]) in (a, b)])
    G_OUT["comparisons"][f"{a} vs {b}"] = dict(trend=fit(R_, "year", lambda k: grp(k) == a), per_degree=fit(R_, "temp", lambda k: grp(k) == a))
# season of flowering: does the herbs' weak warmth response sit in summer flowerers?
def bucket(s):
    m = datetime.datetime.strptime(s["typical_centroid"] + " 2001", "%d %b %Y").month
    return "Apr–Aug" if 4 <= m <= 8 else "Sep–Nov" if 9 <= m <= 11 else "Dec–Mar"
G_OUT["by_season"] = {}
for g in ("Tree", "Shrub", "Herb"):
    for b in ("Apr–Aug", "Sep–Nov", "Dec–Mar"):
        z = [s for s in A["species"] if grp(s["key"]) == g and bucket(s) == b]
        G_OUT["by_season"][f"{g}|{b}"] = dict(n=len(z), **({"per_degree": fit(rows(z), "temp")} if len(z) >= 5 else {}))
json.dump(G_OUT, open(os.path.join(ROOT, "site", "data", "groups.json"), "w"), indent=0, ensure_ascii=False)
print("groups", [(e["group"], e["n"], e.get("trend", {}).get("est"), e.get("per_degree", {}).get("est")) for e in G_OUT["groups"]])

# ---------------------------------------------------------------- 2. the 1970s records
W70 = json.load(open(os.path.join(ROOT, "data", "1970s", "weekly_records.json")))
key = {x["row"]: x["key"] for x in W70 if x["key"]}
WK = {x["row"]: x["weeks"] for x in W70}
assumed = {x["row"] for x in W70 if x["year_assumed"]}


def wkdate(i):   # the sheets have 4 columns per month; each is placed at the middle of its quarter-month
    y = 1974 + i // 48; w = i % 48; m = w // 4 + 1; L = calendar.monthrange(y, m)[1]
    return datetime.date(y, m, 1) + datetime.timedelta(int((w % 4 + .5) * L / 4))


WD = [wkdate(i) for i in range(384)]
doy = lambda d: min((d - datetime.date(d.year, 1, 1)).days, 364)
active = [sum(g[i] != "." for g in WK.values()) for i in range(384)]
GAP = {i for i in range(384) if active[i] < 25}          # weeks when the Gardens as a whole went unrecorded
gap_years = sorted(collections.Counter(1974 + i // 48 for i in GAP).items())

for s in S.values():   # season label offset, as used in the leaflet analysis
    p = s["points"][0]; d = datetime.date.fromisoformat(p[2])
    s["_off"] = p[0] - (d.year if doy(d) >= s["season_start"] else d.year - 1)


def sea(d, st, off):
    dy = doy(d)
    return (d.year if dy >= st else d.year - 1) + off, (dy - st) % 365


def build(mode, keys):
    out = []
    for r, g in WK.items():
        k = key.get(r)
        if k not in keys or r in assumed:
            continue
        s = keys[k]; st = s["season_start"]
        by = collections.defaultdict(list)
        for i, c in enumerate(g):
            if c == "F":
                y, d = sea(WD[i], st, s["_off"]); by[y].append((d, i))
        for y, v in by.items():
            i0 = min(i for _, i in v); i1 = max(i for _, i in v)
            pre, post = g[max(0, i0 - 2):i0], g[i1 + 1:i1 + 3]
            if mode == "strict" and not (("N" in pre or "B" in pre) and ("N" in post or "B" in post or "R" in post)):
                continue
            if mode == "blankN" and (any(j in GAP for j in (i0 - 2, i0 - 1, i1 + 1, i1 + 2)) or i0 < 2 or i1 > 380):
                continue
            ds = [d for d, _ in v]
            out.append(dict(k=k, r=r, y=y, first=min(ds) - 4, mean=float(np.mean(ds)), last=max(ds)))
    return out


def spseason(rows_):
    b = collections.defaultdict(list)
    for x in rows_:
        b[x["k"], x["y"]].append(x)
    return {kk: {m: float(np.mean([x[m] for x in v])) for m in ("first", "mean", "last")} for kk, v in b.items()}


def leaflet_mean(k):
    v = [s for s in S[k]["seasons"] if s["covered"]]
    return (np.mean([s["mean"] for s in v]), len(v)) if len(v) >= 3 else None


def boot(d):
    d = np.asarray(d); bm = [rs.choice(d, len(d)).mean() for _ in range(2000)]
    return dict(est=r1(d.mean()), lo=r1(np.percentile(bm, 2.5)), hi=r1(np.percentile(bm, 97.5)), n=len(d))


def pooled(rows_):
    """Straight-line trend (days/decade) with each plant's own average removed; clustered by plant and year."""
    ks = sorted({r[0] for r in rows_}); c = collections.defaultdict(list)
    for r in rows_:
        c[r[0]].append(r)
    X, Y, g = [], [], []
    for k, v in c.items():
        my = np.mean([r[1] for r in v]); mm = np.mean([r[2] for r in v])
        for r in v:
            X.append([r[1] - my]); Y.append(r[2] - mm); g.append((ks.index(k), r[1]))
    f = sm.OLS(np.array(Y), np.array(X)).fit(cov_type="cluster", cov_kwds=dict(groups=np.array(g)))
    return dict(est=r1(f.params[0] * 10), lo=r1(f.conf_int()[0][0] * 10), hi=r1(f.conf_int()[0][1] * 10))


def label(st, day):
    return (datetime.date(2001, 1, 1) + datetime.timedelta(int(round(st + day)) % 365)).strftime("%-d %b")


short = {k: s for k, s in S.items() if not s["long_flowering"]}
H = dict(modes={}, gap_years=gap_years, n_rows=len(W70), n_named=len(key), n_species=len(set(key.values())),
         n_in_leaflets=len(set(key.values()) & set(S)), n_F=sum(g.count("F") for g in WK.values()))
for mode in ("strict", "blankN"):
    rows_ = build(mode, short); sp = spseason(rows_)
    by = collections.defaultdict(list)
    for (k, y), v in sp.items():
        by[k].append(v)
    by = {k: v for k, v in by.items() if len(v) >= 2 and leaflet_mean(k)}
    diffs, table = [], []
    for k, v in sorted(by.items()):
        lm, nl = leaflet_mean(k); old = np.mean([a["mean"] for a in v]); st = S[k]["season_start"]
        diffs.append(lm - old)
        table.append(dict(key=k, common=S[k]["common"], n70=len(v), mid70=label(st, old), n_leaf=nl, mid_leaf=label(st, lm), diff=r1(lm - old)))
    # where in the season leaflet mentions fall: recorders' last flower vs leaflets' last mention
    last_gap, mid_trim = [], []
    for k, v in by.items():
        cov = [s for s in S[k]["seasons"] if s["covered"]]; st = S[k]["season_start"]
        pf = np.mean([x["first"] for x in v]); pl = np.mean([x["last"] for x in v]) + 4
        la = np.mean([sea(datetime.date.fromisoformat(s["last_date"]), st, 0)[1] for s in cov])
        last_gap.append(la - pl)
        mid_trim.append(np.mean([s["mean"] for s in cov]) - (pf + .75 * (pl - pf) / 2))
    # joined trend 1974-2026, and leaflets only, for the same plants
    a = [(k, y, v["mean"]) for (k, y), v in sp.items() if k in by]
    b = [(k, s["season"], s["mean"]) for k in by for s in S[k]["seasons"] if s["covered"]]
    H["modes"][mode] = dict(n_plants=len(by), n_seasons70=len(a), diff=boot(diffs), n_earlier=int(sum(np.array(diffs) < 0)),
                            joined=pooled(a + b), leaflets_only=pooled(b), last_gap=boot(last_gap), diff_trimmed=boot(mid_trim),
                            table=table)

# warmth within 1974-81, every named plant (it need not appear in the leaflets)
T = {}
for var in ("tmax", "tmin"):
    for r in csv.reader(open(os.path.join(ROOT, "data", "climate", f"acorn_070351_{var}.csv"))):
        if r and r[0][:2] in ("19", "20") and len(r) > 1 and r[1].strip():
            try:
                T.setdefault(r[0], {})[var] = float(r[1])
            except ValueError:
                pass
for r in csv.DictReader(open(os.path.join(ROOT, "data", "climate", "canberra_daily.csv"))):
    if r["tmax"] and r["date"] not in T:
        T[r["date"]] = dict(tmax=float(r["tmax"]), tmin=float(r["tmin"]))
tm = {datetime.date.fromisoformat(d): (v["tmax"] + v["tmin"]) / 2 for d, v in T.items() if len(v) == 2}


def win(end, n):
    v = [tm.get(end - datetime.timedelta(i)) for i in range(1, n + 1)]; v = [x for x in v if x is not None]
    return np.mean(v) if len(v) > .8 * n else None


def plant_years(mode):
    out = []
    for r, g in WK.items():
        if r not in key or r in assumed:
            continue
        F = [i for i, c in enumerate(g) if c == "F"]
        if not F:
            continue
        runs = [[F[0], F[0]]]
        for i in F[1:]:
            if i - runs[-1][1] <= 3: runs[-1][1] = i
            else: runs.append([i, i])
        an = np.angle(np.mean([np.exp(2j * np.pi * doy(WD[i]) / 365) for i in F])) / (2 * np.pi) * 365 % 365
        best = {}
        for a_, b_ in runs:
            if b_ - a_ > 25:
                continue
            pre, post = g[max(0, a_ - 2):a_], g[b_ + 1:b_ + 3]
            if mode == "strict" and not (set(pre) & {"N", "B"} and set(post) & {"N", "B", "R"}):
                continue
            if any(j in GAP for j in (a_ - 1, a_ - 2, b_ + 1, b_ + 2)) or a_ < 2 or b_ > 380:
                continue
            c = WD[a_] + (WD[b_] - WD[a_]) / 2
            y = min((1973, *range(1974, 1983)), key=lambda y: abs((c - datetime.date(y, 1, 1)).days - an))
            if abs((c - datetime.date(y, 1, 1)).days - an) < 90 and (y not in best or b_ - a_ > best[y][2]):
                best[y] = ((c - datetime.date(y, 1, 1)).days, (WD[a_] - datetime.date(y, 1, 1)).days, b_ - a_)
        if len(best) >= 3:
            mf = np.mean([v[1] for v in best.values()])
            for y, v in best.items():
                out.append((r, y, v[0], datetime.date(y, 1, 1) + datetime.timedelta(int(mf))))
    return out


def warmth(R_, W, drop=None):
    c = collections.defaultdict(list)
    for x in R_:
        if x[1] != drop:
            c[x[0]].append((x[1], x[2], win(x[3], W)))
    X, Y, yr = [], [], []
    for v in c.values():
        if len(v) < 2: continue
        m = np.mean(v, axis=0)
        for a_ in v:
            X.append(a_[2] - m[2]); Y.append(a_[1] - m[1]); yr.append(a_[0])
    X, Y, yr = map(np.array, (X, Y, yr)); b_ = X @ Y / (X @ X)
    if drop is not None:
        return r1(b_)
    e_ = Y - b_ * X; us = np.unique(yr); G_ = len(us)   # clustered by year: the years share weather
    se = math.sqrt(G_ / (G_ - 1) * sum((X[yr == u] @ e_[yr == u]) ** 2 for u in us)) / (X @ X); t = stats.t.ppf(.975, G_ - 1)
    return dict(est=r1(b_), lo=r1(b_ - t * se), hi=r1(b_ + t * se), n_plants=len(c), n_plant_years=len(X),
                drop_one=[warmth(R_, W, u) for u in range(1974, 1982)])


for mode in ("strict", "blankN"):
    R_ = plant_years(mode)
    H["modes"][mode]["warmth"] = {str(W): warmth(R_, W) for W in (60, 90)}
yr_mean = lambda y: np.mean([v for d, v in tm.items() if d.year == y])
H["temp_1970s"] = r1(np.mean([yr_mean(y) for y in range(1974, 1982)]))
H["temp_recent"] = r1(np.mean([yr_mean(y) for y in range(1997, A["last_full_year"] + 1)]))
H["cooler_by"] = r1(H["temp_recent"] - H["temp_1970s"])
json.dump(H, open(os.path.join(ROOT, "site", "data", "history.json"), "w"), indent=0, ensure_ascii=False)
for m, v in H["modes"].items():
    print(m, v["n_plants"], "diff", v["diff"], "joined", v["joined"], "leaf", v["leaflets_only"], "lastgap", v["last_gap"], "trim", v["diff_trimmed"],
          "warmth", {w: (x["est"], x["lo"], x["hi"], x["n_plants"], min(x["drop_one"]), max(x["drop_one"])) for w, x in v["warmth"].items()})
print("cooler by", H["cooler_by"])
