"""Second round: realistic (morning) lineups, spread of quality, when the gain comes. usage: evaluate2.py DATA_DIR"""
import sys, numpy as np, pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
F = pd.read_csv(sys.argv[1].rstrip("/") + "/features2.csv.gz")
F = F[(F.season_id > 20152016) & (F.h_ok * F.a_ok * F.h_gok * F.a_gok == 1)].reset_index(drop=True)
print("morning goalie guess right %.3f" % np.nanmean(np.r_[F.h_ghit, F.a_ghit]))
for s in ("h_", "a_"): F[s+"gsvm"] = F[s+"gsvm"].fillna(0)
for c in [c[2:] for c in F if c.startswith("h_")]: F["D_" + c] = F["h_" + c] - F["a_" + c]
for a in ("f3", "d2"):                             # stars against the other side's top pair / depth
    F["X_"+a] = F["h_"+a] * F["a_"+a]
F["X_f3d2"] = F.h_f3 * F.a_d2 - F.a_f3 * F.h_d2
F = F.fillna(0)
nog = ["d_xg", "d_goals", "d_xgev", "d_attev", "d_xgpp", "d_pen", "winpct", "h_b2b", "a_b2b"]
B = nog + ["D_gsv"]
role = ["D_f3", "D_f6", "D_f12", "D_d2", "D_d4", "D_d6"]
S = {"BASE": B, "base_no_goalie": nog, "base_morning_goalie": nog + ["D_gsvm"],
     "+gar_actual_lineup": B + ["D_lg"], "+gar+change": B + ["D_lg", "D_dg"], "+lineup": B + ["D_lr", "D_lg", "D_dr", "D_dg"],
     "morning_all(prev lineup)": nog + ["D_gsvm", "D_lgm"], "prev_lineup+actual_goalie": B + ["D_lgm"],
     "+gar+role_spread": B + ["D_lg"] + role, "role_only": B + role, "+gar+star/weak": B + ["D_lg", "D_best", "D_worst6"],
     "+gar+star_vs_pair": B + ["D_lg", "X_f3d2"], "+gar+goalie_shotmix": B + ["D_lg", "D_gmatch"], "+gar+continuity": B + ["D_lg", "D_cont"],
     "+gar+shiftload": B + ["D_lg", "D_load4", "D_load1", "D_over"], "lineup+goalie only(no team form)": ["D_lg", "D_gsv", "h_b2b", "a_b2b"]}
T = [s for s in sorted(F.season_id.unique()) if s >= 20182019]
ll = lambda y, p: -(y * np.log(p) + (1 - y) * np.log(1 - p))
def walk(cols, C=.02):
    out = np.full(len(F), np.nan)
    for t in T:
        a, b = F.season_id < t, F.season_id == t
        out[b] = make_pipeline(StandardScaler(), LogisticRegression(C=C, max_iter=2000)).fit(F.loc[a, cols], F.y[a]).predict_proba(F.loc[b, cols])[:, 1]
    return out
te = F.season_id.isin(T).to_numpy(); Y = F.y[te].to_numpy(); s = F.season_id[te].to_numpy(); conf = s >= 20242025
rng = np.random.default_rng(1); idx = rng.integers(0, len(Y), (2000, len(Y)))
P = {k: walk(v)[te] for k, v in S.items()}; L = {k: ll(Y, p) for k, p in P.items()}
def cmp(ref):
    print("\nversus", ref, "| games", len(Y))
    for k in S:
        d = L[k] - L[ref]; b = d[idx].mean(1)
        print("%-34s %.5f %.4f | %+.5f [%+.5f %+.5f] dev %+.5f conf %+.5f %d/8" % (k, L[k].mean(), ((P[k] > .5) == Y).mean(), d.mean(), *np.percentile(b, [2.5, 97.5]), d[~conf].mean(), d[conf].mean(), sum(d[s == t].mean() < 0 for t in T)))
cmp("BASE"); cmp("+gar_actual_lineup")
print("\nregularisation"); 
for C in (.0005, .002, .02, .5): print(C, "base %.5f gar %.5f" % (ll(Y, walk(S["BASE"], C)[te]).mean(), ll(Y, walk(S["+gar+change"], C)[te]).mean()))
print("\nper season"); print(pd.DataFrame({k: pd.Series(L[k]).groupby(s).mean() for k in ("BASE", "+gar_actual_lineup", "+gar+change", "+lineup", "morning_all(prev lineup)")}).round(4).to_string())
n = F.groupby("season_id").cumcount()[te].to_numpy() / F.groupby("season_id").y.transform("size")[te].to_numpy()
d = L["+gar+change"] - L["BASE"]
print("\ngain by part of season"); print(pd.Series(d).groupby(pd.cut(n, [-.01, .15, .33, .66, 1])).agg(["mean", "sem", "size"]).round(5).to_string())
mv = np.abs(P["+gar+change"] - P["BASE"]); print("gain by how far the two forecasts differ"); print(pd.Series(d).groupby(pd.cut(mv, [-1, .01, .02, .04, .06, 1])).agg(["mean", "sem", "size"]).round(5).to_string())
print("\nabsences: team missing usual quality (D_dg quintiles), actual home win minus BASE forecast"); q = pd.qcut(F.D_dg[te].to_numpy(), 5); print(pd.DataFrame({"r": Y - P["BASE"], "g": F.D_dg[te].to_numpy()}).groupby(q, observed=True).agg(r=("r", "mean"), g=("g", "mean"), n=("r", "size")).round(4).to_string())
p = P["+gar+change"]; print("\ncalibration +gar+change"); print(pd.DataFrame({"p": p, "y": Y}).groupby(pd.cut(p, [0, .35, .4, .45, .5, .55, .6, .65, .7, 1]), observed=True).agg(n=("y", "size"), pred=("p", "mean"), won=("y", "mean")).round(3).to_string())
m = make_pipeline(StandardScaler(), LogisticRegression(C=.02)).fit(F[B + ["D_lg", "D_dg"]], F.y)
c = pd.Series(m[-1].coef_[0] / m[0].scale_, B + ["D_lg", "D_dg"]); print("\nraw coefs"); print(c.round(3).to_string()); print("win prob points per 0.1 goal/game of lineup quality at 50%%: %.2f" % (25 * .1 * c.D_lg))
