"""Pre-game features for every regular-season game, using only earlier games.
usage: build_features.py DATA_DIR   (writes DATA_DIR/features2.csv.gz)"""
import sys, numpy as np, pandas as pd
from collections import defaultdict, deque
D = sys.argv[1].rstrip("/") + "/"
rd = lambda f, **k: pd.read_csv(D + f, **k)
sch = rd("schedule.csv.gz").sort_values(["game_date", "start_time_utc", "game_id"]).reset_index(drop=True)
sch["date"] = pd.to_datetime(sch.game_date)
sch["y"] = (sch.home_score > sch.away_score).astype(int)
sch["ot"] = (sch.last_period_type != "REG").astype(int)
FIRST_TEST = 20182019
games = set(sch.game_id)

# ---------------------------------------------------------------- shots -> team-game metrics
sh = rd("shots.csv.gz")
sh = sh[sh.game_id.isin(games) & (sh.period <= 4)].copy()
tf = lambda s: s.astype(str).str.lower().isin(["t", "true", "1"])
sh["is_home"], sh["empty_net"] = tf(sh.is_home), tf(sh.empty_net)
sh["goal"] = (sh.event == "GOAL").astype(int)
sh = sh[~sh.empty_net]
own = np.where(sh.is_home, sh.home_skaters, sh.away_skaters)
opp = np.where(sh.is_home, sh.away_skaters, sh.home_skaters)
sh["state"] = np.select([(own == 5) & (opp == 5), own > opp, own < opp], ["ev", "pp", "sh"], "oth")
diff = (sh.home_goals - sh.away_goals).clip(-3, 3)
old = sh.season_id < FIRST_TEST                     # score factors only from pre-test seasons
ev = sh.state == "ev"
hs = sh[old & ev].assign(d=diff).groupby("d").apply(lambda g: g.x_goal[g.is_home].sum() / g.x_goal.sum())
p = diff.map(hs).fillna(.5)
sh["w"] = np.where(ev, np.where(sh.is_home, .5 / p, .5 / (1 - p)), 1.0)
sh["xga"] = sh.x_goal * sh.w
sh["cls"] = np.select([sh.x_goal < .08, sh.x_goal < .2], ["lo", "md"], "hi")
key = [sh.game_id, sh.is_home]
M = pd.DataFrame({
    "xg": sh.x_goal.groupby(key).sum(), "goals": sh.goal.groupby(key).sum(),
    "xgev": (sh.xga * ev).groupby(key).sum(), "attev": (sh.w * ev).groupby(key).sum(),
    "xgpp": (sh.x_goal * (sh.state == "pp")).groupby(key).sum(),
    **{"x" + c: (sh.x_goal * (sh.cls == c)).groupby(key).sum() for c in ("lo", "md", "hi")}})
ea = rd("events_agg.csv.gz")
pen = ea[ea.type_key == "penalty"].groupby(["game_id", "owner_team_id"])["count"].sum()
METR = ["xg", "goals", "xgev", "attev", "xgpp", "xlo", "xmd", "xhi", "pen"]
mh = M.xs(True, level=1).reindex(sch.game_id); ma = M.xs(False, level=1).reindex(sch.game_id)
H = {m: mh[m].to_numpy(float) for m in METR[:-1]}; A = {m: ma[m].to_numpy(float) for m in METR[:-1]}
H["pen"] = pen.reindex(pd.MultiIndex.from_arrays([sch.game_id, sch.home_team_id])).fillna(0).to_numpy(float)
A["pen"] = pen.reindex(pd.MultiIndex.from_arrays([sch.game_id, sch.away_team_id])).fillna(0).to_numpy(float)
ht, at, seas = sch.home_team_id.to_numpy(), sch.away_team_id.to_numpy(), sch.season_id.to_numpy()

def rate(h, a, k, carry):
    """Opponent-adjusted online ratings. Returns pre-game off/def of home and away, league mean."""
    O, Df = defaultdict(float), defaultdict(float)
    mu, hfa, n = np.nanmean(np.r_[h[:200], a[:200]]), 0.0, len(h)
    out = np.zeros((n, 5)); cur = None
    for i in range(n):
        if seas[i] != cur:
            cur = seas[i]
            for t in list(O): O[t] *= carry
            for t in list(Df): Df[t] *= carry
        x, z = ht[i], at[i]
        out[i] = O[x], Df[x], O[z], Df[z], mu
        if np.isnan(h[i]) or np.isnan(a[i]): continue
        eh = h[i] - (mu + hfa + O[x] + Df[z]); ea_ = a[i] - (mu - hfa + O[z] + Df[x])
        O[x] += k * eh; Df[z] += k * eh; O[z] += k * ea_; Df[x] += k * ea_
        mu += .002 * (eh + ea_) / 2; hfa += .002 * (eh - ea_) / 2
    return out

F = sch[["game_id", "season_id", "game_date", "home_team_id", "away_team_id", "y", "ot", "home_score", "away_score"]].copy()
gd = (sch.home_score - sch.away_score).to_numpy(float)
early = (seas > 20152016) & (seas < FIRST_TEST)      # tuning seasons only
R = {}
for m in METR:
    best = None
    for k in (.003, .006, .01, .02, .035, .05):
        for c in (.4, .6, .8, .95, 1.):
            r = rate(H[m], A[m], k, c)
            sig = (r[:, 0] - r[:, 1]) - (r[:, 2] - r[:, 3])
            s = abs(np.corrcoef(sig[early], gd[early])[0, 1])
            if best is None or s > best[0]: best = (s, k, c, r)
    R[m] = best[3]; print("rating", m, "corr %.3f k %.3f carry %.2f" % best[:3])
    r = best[3]
    F["d_" + m] = (r[:, 0] - r[:, 1]) - (r[:, 2] - r[:, 3])
# Elo and season results
E = defaultdict(lambda: 1500.); elo = np.zeros(len(sch)); wp = np.zeros(len(sch)); cur = None
W, N = defaultdict(float), defaultdict(float)
for i in range(len(sch)):
    if seas[i] != cur:
        cur = seas[i]; W.clear(); N.clear()
        for t in list(E): E[t] = 1500 + .7 * (E[t] - 1500)
    x, z = ht[i], at[i]; elo[i] = E[x] - E[z]
    wp[i] = (W[x] + 10) / (N[x] + 20) - (W[z] + 10) / (N[z] + 20)
    e = 1 / (1 + 10 ** (-(elo[i] + 35) / 400)); s = .5 if sch.ot[i] else float(sch.y[i])
    d = 6 * np.log(abs(gd[i]) + 1) / np.log(2) * (s - e); E[x] += d; E[z] -= d
    W[x] += s; W[z] += 1 - s; N[x] += 1; N[z] += 1
F["elo"], F["winpct"] = elo, wp

# ---------------------------------------------------------------- shifts
S = rd("shifts.csv.gz"); S = S[S.game_id.isin(games)]
g = S.groupby("player_id").agg(ms=("shifts", "median"), mx=("toi", "max"))
GOAL = set(g.index[(g.ms <= 6) & (g.mx > 1200)]); print("goalies", len(GOAL))
raw = rd("raw_shifts.csv.gz", usecols=["game_id", "player_id", "team_id", "start_sec", "end_sec"])
raw = raw[raw.player_id.isin(GOAL) & raw.game_id.isin(games)]
SG, SK = S[S.player_id.isin(GOAL)], S[~S.player_id.isin(GOAL)]
starter = SG.sort_values(["first_sec", "toi"], ascending=[True, False]).drop_duplicates(["game_id", "team_id"]).set_index(["game_id", "team_id"]).player_id.to_dict()
# shots faced per goalie-game
hid, aid = dict(zip(sch.game_id, ht)), dict(zip(sch.game_id, at))
sh["dteam"] = np.where(sh.is_home, sh.game_id.map(aid), sh.game_id.map(hid))
cnt = SG.groupby(["game_id", "team_id"]).player_id.nunique()
sh["gid"] = [starter.get(t, -1) for t in zip(sh.game_id, sh.dteam)]
multi = set(cnt.index[cnt > 1])
iv = defaultdict(list)
for r in raw.itertuples(index=False):
    if (r.game_id, r.team_id) in multi: iv[(r.game_id, r.team_id)].append((r.start_sec, r.end_sec, r.player_id))
mask = np.array([t in multi for t in zip(sh.game_id, sh.dteam)])
sub = sh[mask]; sh["gid"] = sh.gid.astype("float64")
if mask.any(): sh.loc[mask, "gid"] = np.array([next((pid for a, b, pid in iv[(gi, dt)] if a < t <= b), gd_) for gi, dt, t, gd_ in zip(sub.game_id, sub.dteam, sub.game_sec, sub.gid)], dtype="float64")
gg = sh[sh.gid > 0].groupby(["gid", "game_id", "cls"]).agg(x=("x_goal", "sum"), g=("goal", "sum")).unstack(fill_value=0)
gdate = dict(zip(sch.game_id, sch.date)); gperf = defaultdict(dict)
for (pid, gi), row in zip(gg.index, gg.to_numpy()): gperf[gi][pid] = row   # x hi,lo,md ; g hi,lo,md
CL = ["hi", "lo", "md"]

# prior-season player quality
rap, gar = rd("rapm.csv.gz"), rd("gar.csv.gz")
rap["v"] = rap.xgf60 - rap.xga60
def prior(df, val, toi, t, K):
    """toi-weighted (1, .6, .35) mean of the three seasons before t, shrunk to replacement."""
    y0 = t // 10000; num, den = defaultdict(float), defaultdict(float)
    for lag, w in ((1, 1.), (2, .6), (3, .35)):
        d = df[df.season_id == (y0 - lag) * 10000 + y0 - lag + 1]
        for pid, v, s in zip(d.player_id, d[val], d[toi]): num[pid] += w * v * s; den[pid] += w * s
    return {q: num[q] / (den[q] + K) for q in num}
tcol = "toi_sec" if "toi_sec" in gar else [c for c in gar if "toi" in c][0]
gar["g60"] = gar.gar / gar[tcol].clip(lower=1) * 3600

XY = {"ANA":(33.8,-117.9),"ARI":(33.5,-112.2),"BOS":(42.4,-71.1),"BUF":(42.9,-78.9),"CGY":(51.0,-114.1),"CAR":(35.8,-78.7),"CHI":(41.9,-87.7),"COL":(39.7,-105.0),"CBJ":(40.0,-83.0),"DAL":(32.8,-96.8),"DET":(42.3,-83.1),"EDM":(53.5,-113.5),"FLA":(26.2,-80.3),"LAK":(34.0,-118.3),"MIN":(44.9,-93.1),"MTL":(45.5,-73.6),"NSH":(36.2,-86.8),"NJD":(40.7,-74.2),"NYI":(40.7,-73.6),"NYR":(40.8,-74.0),"OTT":(45.3,-75.9),"PHI":(39.9,-75.2),"PIT":(40.4,-80.0),"SJS":(37.3,-121.9),"SEA":(47.6,-122.4),"STL":(38.6,-90.2),"TBL":(27.9,-82.5),"TOR":(43.6,-79.4),"UTA":(40.8,-111.9),"VAN":(49.3,-123.1),"VGK":(36.1,-115.2),"WSH":(38.9,-77.0),"WPG":(49.9,-97.1)}
def km(a, b):
    a, b = np.radians(a), np.radians(b)
    h = np.sin((b[0]-a[0])/2)**2 + np.cos(a[0])*np.cos(b[0])*np.sin((b[1]-a[1])/2)**2
    return 12742 * np.arcsin(np.sqrt(h))
roster = defaultdict(list)
for r in SK.itertuples(index=False): roster[(r.game_id, r.team_id)].append((r.player_id, r.toi, r.late_toi))
ptoi = {}                                   # EWMA ice time per skater
hist = defaultdict(lambda: deque(maxlen=8))  # skater: (date, toi)
dressed = defaultdict(lambda: deque(maxlen=10))  # team: sets of skaters
lv = {}                                      # team EWMA lineup value
last = defaultdict(lambda: deque(maxlen=8))  # team: (date, coord, tz, ot)
ghist = defaultdict(lambda: deque(maxlen=8)); gst = {}   # goalie: decayed xG/goals by class
prevros = {}; tg = defaultdict(lambda: deque(maxlen=10)); POS = gar.drop_duplicates('player_id', keep='last').set_index('player_id').position_group.to_dict()
GDEC = .5 ** (1 / 365.)                      # goalie evidence half-life one year
K_ALL, K_CL = 120., 80.
off = sch.get("venue_utc_offset")
tz = off.astype(str).str.extract(r"(-?\d+)")[0].astype(float).fillna(-5).to_numpy() if off is not None else np.full(len(sch), -5.)
rows, cur = [], None
for i, r in enumerate(sch.itertuples(index=False)):
    if r.season_id != cur:
        cur = r.season_id
        PR = prior(rap, "v", "toi_sec", cur, 40000.); PG = prior(gar, "g60", tcol, cur, 40000.)
        for d in (last, dressed, tg): d.clear()
        lv.clear(); hist.clear()
    f = {}
    c = XY.get(r.home_abbrev, (40., -90.))
    for side, tid, ab, oi in (("h", r.home_team_id, r.home_abbrev, 1), ("a", r.away_team_id, r.away_abbrev, 0)):
        L = last[tid]
        rest = (r.date - L[-1][0]).days if L else 5
        f[side+"_b2b"] = float(rest == 1); f[side+"_rest"] = min(rest, 4)
        f[side+"_g7"] = sum((r.date - d[0]).days <= 7 for d in L)
        f[side+"_4in6"] = float(sum((r.date - d[0]).days <= 5 for d in L) >= 3)
        f[side+"_km"] = km(L[-1][1] if L else XY.get(ab, c), c) / 1000
        f[side+"_tz"] = abs(tz[i] - L[-1][2]) if L else 0.
        f[side+"_lastot"] = float(bool(L) and L[-1][3] and rest <= 2)
        ros = roster.get((r.game_id, tid), []); f[side+"_ok"] = float(len(ros) >= 16)
        if ros:
            pt = np.array([ptoi.get(p, 660.) for p, _, _ in ros]); w = pt / pt.sum() * 18000
            # replacement: unknown players get a small negative
            v = np.array([PR.get(p, -.03) for p, _, _ in ros]); gq = np.array([PG.get(p, 0.) for p, _, _ in ros])
            VR, VG = (w * v).sum() / 3600, (w * gq).sum() / 3600
            bR, bG = lv.get(tid, (VR, VG))
            f.update({side+"_lr": VR, side+"_lg": VG, side+"_dr": VR - bR, side+"_dg": VG - bG})
            # morning version: the skaters of the previous game, before today's lineup is known
            pr = prevros.get(tid, ros); pw = np.array([ptoi.get(p, 660.) for p, _, _ in pr]); pw = pw / pw.sum() * 18000
            f[side+"_lgm"] = sum(a * PG.get(p, 0.) for (p, _, _), a in zip(pr, pw)) / 3600
            f[side+"_lrm"] = sum(a * PR.get(p, -.03) for (p, _, _), a in zip(pr, pw)) / 3600
            # how the quality is spread: goals above replacement per game by role
            val = w * gq / 3600; fw = np.array([POS.get(p, "F") != "D" for p, _, _ in ros])
            for nm, sel, a0, b0 in (("f3", fw, 0, 3), ("f6", fw, 3, 6), ("f12", fw, 6, 13), ("d2", ~fw, 0, 2), ("d4", ~fw, 2, 4), ("d6", ~fw, 4, 8)):
                order = np.argsort(-w[sel]); f[side+"_"+nm] = val[sel][order][a0:b0].sum()
            f[side+"_best"] = np.sort(val)[-1]; f[side+"_worst6"] = np.sort(val)[:6].sum()
            lo4 = lo1 = 0.; hv = 0.
            for (p, _, _), wi, a_ in zip(ros, w, pt):
                m4 = sum(t for d, t in hist[p] if (r.date - d).days <= 4); m1 = sum(t for d, t in hist[p] if (r.date - d).days <= 1)
                lo4 += wi / 18000 * m4; lo1 += wi / 18000 * m1; hv += wi / 18000 * max(0, m1 - a_)
            f.update({side+"_load4": lo4 / 60, side+"_load1": lo1 / 60, side+"_over": hv / 60})
            dr = dressed[tid]
            f[side+"_cont"] = float(np.mean([sum(p in s for s in dr) / len(dr) for p, _, _ in ros])) if dr else 1.
        cand = list(tg[tid])
        if cand:
            cs = sorted(set(cand), key=lambda q: -cand.count(q)); q = cs[0]
            if len(cs) > 1 and L and rest == 1 and cand[-1] == q: q = cs[1]
            st = gst.get(q); dec = GDEC ** (r.date - st[0]).days if st else 0
            f[side+"_gsvm"] = (st[1].sum() - st[2].sum()) * dec / (st[1].sum() * dec + K_ALL) if st else 0.
            f[side+"_ghit"] = float(q == starter.get((r.game_id, tid)))
        G = starter.get((r.game_id, tid)); f[side+"_gok"] = float(G is not None)
        if G is not None:
            st = gst.get(G)
            x = g_ = np.zeros(3)
            if st is not None:
                dec = GDEC ** (r.date - st[0]).days; x, g_ = st[1] * dec, st[2] * dec
            allr = (x.sum() - g_.sum()) / (x.sum() + K_ALL); f[side+"_gsv"] = allr; f[side+"_gxp"] = np.log1p(x.sum())
            # opponent's expected shot mix times class-specific residual skill
            mix = np.array([R["x"+k][i][0 if oi == 0 else 2] + R["x"+k][i][4] for k in CL])
            own_def = np.array([R["x"+k][i][1 if oi == 1 else 3] for k in CL])
            exp = np.clip(mix + own_def, .05, None)
            cr = (x - g_ + K_CL * allr) / (x + K_CL)
            avgmix = np.array([R["x"+k][i][4] for k in CL])
            f[side+"_gmatch"] = ((cr - allr) * exp).sum() - ((cr - allr) * avgmix).sum()
            f[side+"_gcls"] = ((cr - allr) * avgmix).sum()
            f[side+"_g_b2b"] = float(bool(ghist[G]) and (r.date - ghist[G][-1]).days == 1)
            f[side+"_g7g"] = sum((r.date - d).days <= 7 for d in ghist[G])
    # style / special teams, expected from pre-game ratings
    P, Q, X = R["pen"][i], R["xgpp"][i], R["attev"][i]
    # PP xG ratings already hold volume; matchup = opponent's indiscipline x own PP strength
    f["st_h"] = (P[2] + P[1]) * (Q[0] + Q[3]); f["st_a"] = (P[0] + P[3]) * (Q[2] + Q[1])
    f["pace"] = X[0] + X[1] + X[2] + X[3]
    qh = R["xhi"][i]; ql = R["xlo"][i]
    f["sty_h"] = qh[0] * qh[3] - ql[0] * ql[3]; f["sty_a"] = qh[2] * qh[1] - ql[2] * ql[1]
    f["tot"] = R["xg"][i][:4].sum(); f["totg"] = R["goals"][i][:4].sum()
    rows.append(f)
    # ---- update state after the game
    for tid in (r.home_team_id, r.away_team_id):
        last[tid].append((r.date, c, tz[i], r.ot))
        ros = roster.get((r.game_id, tid), [])
        if ros:
            pt = np.array([ptoi.get(p, 660.) for p, _, _ in ros]); w = pt / pt.sum() * 18000
            VR = sum(a * PR.get(p, -.03) for (p, _, _), a in zip(ros, w)) / 3600; VG = sum(a * PG.get(p, 0.) for (p, _, _), a in zip(ros, w)) / 3600
            b = lv.get(tid, (VR, VG)); lv[tid] = (b[0] + .05 * (VR - b[0]), b[1] + .05 * (VG - b[1]))
            dressed[tid].append({p for p, _, _ in ros})
            for p, t, _ in ros:
                ptoi[p] = ptoi[p] + .15 * (t - ptoi[p]) if p in ptoi else float(t); hist[p].append((r.date, t))
        G = starter.get((r.game_id, tid))
        if G is not None: ghist[G].append(r.date); tg[tid].append(G)
        if ros: prevros[tid] = ros
    for pid, row in gperf.get(r.game_id, {}).items():
        x, g_ = row[:3].astype(float), row[3:].astype(float); st = gst.get(pid)
        if st is not None:
            dec = GDEC ** (r.date - st[0]).days; x, g_ = x + st[1] * dec, g_ + st[2] * dec
        gst[pid] = (r.date, x, g_)
F = pd.concat([F, pd.DataFrame(rows)], axis=1)
F.to_csv(D + "features2.csv.gz", index=False); print("features", F.shape, "lineups ok %.4f goalies ok %.4f" % (((F.h_ok * F.a_ok).mean()), (F.h_gok * F.a_gok).mean()))
