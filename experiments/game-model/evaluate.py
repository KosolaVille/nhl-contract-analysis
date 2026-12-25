"""Walk-forward test: train on seasons before t, test on t. usage: evaluate.py DATA_DIR"""
import sys, numpy as np, pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
F = pd.read_csv(sys.argv[1].rstrip("/") + "/features.csv.gz")
F = F[(F.season_id > 20152016) & (F.h_ok * F.a_ok * F.h_gok * F.a_gok == 1)].reset_index(drop=True)
for c in [c[2:] for c in F if c.startswith("h_")]: F["D_" + c] = F["h_" + c] - F["a_" + c]
F["D_st"] = F.st_h - F.st_a; F["D_sty"] = F.sty_h - F.sty_a
F["pace_xg"] = F.pace * F.d_xg; F["absd"] = F.d_xg.abs(); F["late"] = F.groupby("season_id").cumcount() / 1300
F["cov"] = (F.season_id == 20202021).astype(int)
for c in F.columns[F.isna().any()]: print("nan", c, F[c].isna().sum())
F = F.fillna(0)
team = ["d_xg", "d_goals", "d_xgev", "d_attev", "d_xgpp", "d_pen", "winpct"]
B = team + ["D_gsv", "h_b2b", "a_b2b"]
line = ["D_lr", "D_lg", "D_dr", "D_dg"]
fat = ["D_rest", "D_g7", "h_4in6", "a_4in6", "D_km", "D_tz", "D_lastot", "D_load4", "D_load1", "D_over", "h_g_b2b", "a_g_b2b", "D_g7g"]
S = {"home_only": [], "elo": ["elo"], "team": team, "BASE(moneypuck-like)": B,
     "+lineup": B + line, "+lineup_gar_only": B + ["D_lg", "D_dg"], "+lineup_change_only": B + ["D_dr", "D_dg"],
     "+schedule": B + ["D_rest", "D_g7", "D_km", "D_tz", "h_4in6", "a_4in6"],
     "+shift_load": B + ["D_load4", "D_load1", "D_over", "D_lastot"], "+goalie_rest": B + ["h_g_b2b", "a_g_b2b", "D_g7g"], "+all_fatigue": B + fat,
     "+goalie_x_shotmix": B + ["D_gmatch"], "+goalie_class": B + ["D_gcls", "D_gmatch"],
     "+special_teams_matchup": B + ["D_st"], "+style": B + ["D_sty", "pace_xg"], "+continuity": B + ["D_cont"],
     "+line+fat": B + line + fat, "ALL": B + line + fat + ["D_gmatch", "D_gcls", "D_st", "D_sty", "pace_xg", "D_cont", "elo"],
     "small": ["d_xg", "d_goals", "D_gsv", "h_b2b", "a_b2b", "D_lg", "D_dg"]}
T = [s for s in sorted(F.season_id.unique()) if s >= 20182019]
ll = lambda y, p: -(y * np.log(p) + (1 - y) * np.log(1 - p))
def walk(cols, y="y", model=None):
    out = np.full(len(F), np.nan)
    for t in T:
        a, b = F.season_id < t, F.season_id == t
        if not cols: out[b] = F.loc[a, y].mean(); continue
        m = model() if model else make_pipeline(StandardScaler(), LogisticRegression(C=.02, max_iter=2000))
        m.fit(F.loc[a, cols], F.loc[a, y]); out[b] = m.predict_proba(F.loc[b, cols])[:, 1]
    return out
P = {k: walk(v) for k, v in S.items()}
P["ALL_boosted"] = walk(S["ALL"], model=lambda: HistGradientBoostingClassifier(max_iter=120, learning_rate=.03, max_leaf_nodes=6, min_samples_leaf=150, l2_regularization=20))
te = F.season_id.isin(T); Y = F.y[te].to_numpy(); s = F.season_id[te].to_numpy(); rng = np.random.default_rng(1)
idx = rng.integers(0, len(Y), (2000, len(Y))); base = ll(Y, P["BASE(moneypuck-like)"][te])
conf = s >= 20242025
print("test games", len(Y), "confirm games", conf.sum())
print("%-26s %7s %6s | %8s  95%% CI vs base        | dev      confirm  better seasons" % ("model", "logloss", "acc", "diff"))
for k, p in P.items():
    l = ll(Y, p[te]); d = l - base; b = d[idx].mean(1)
    print("%-26s %.5f %.4f | %+.5f [%+.5f %+.5f] | %+.5f %+.5f %d/%d" % (k, l.mean(), ((p[te] > .5) == Y).mean(), d.mean(), *np.percentile(b, [2.5, 97.5]), d[~conf].mean(), d[conf].mean(), sum(d[s == t].mean() < 0 for t in T), len(T)))
print("\nper season logloss"); print(pd.DataFrame({k: pd.Series(ll(Y, p[te])).groupby(s).mean() for k, p in P.items() if k in ("home_only", "elo", "BASE(moneypuck-like)", "+lineup", "+line+fat", "ALL", "small")}).round(4).to_string())
p = P["ALL"][te]; q = pd.cut(p, [0, .35, .4, .45, .5, .55, .6, .65, .7, 1]); print("\ncalibration ALL"); print(pd.DataFrame({"p": p, "y": Y}).groupby(q, observed=True).agg(n=("y", "size"), pred=("p", "mean"), won=("y", "mean")).round(3).to_string())
print("\nfull-sample standardized coefs (x100), ALL"); m = make_pipeline(StandardScaler(), LogisticRegression(C=.02, max_iter=2000)).fit(F[S["ALL"]], F.y)
print((pd.Series(m[-1].coef_[0], S["ALL"]) * 100).round(1).to_string())
print("\novertime (goes past regulation)"); yo = F.ot[te].to_numpy(); o0 = ll(yo, walk([], "ot")[te])
for k, c in {"close": ["absd"], "close+total": ["absd", "tot", "totg", "pace"], "+late": ["absd", "tot", "totg", "pace", "late"]}.items():
    d = ll(yo, walk(c, "ot")[te]) - o0; print(k, "%.5f %+.5f [%+.5f %+.5f]" % (o0.mean() + d.mean(), d.mean(), *np.percentile(d[idx].mean(1), [2.5, 97.5])))
print("\nraw effects: home win rate"); 
for c in ("h_b2b", "a_b2b", "h_g_b2b", "a_g_b2b"): print(c, F.groupby(c).y.agg(["mean", "size"]).round(3).to_dict())
pb = P["ALL"]; b4 = P["BASE(moneypuck-like)"]; mv = np.abs(pb - b4)[te]; print("\nmean |ALL-BASE| %.3f, >5pp: %.3f; pred sd ALL %.3f" % (mv.mean(), (mv > .05).mean(), pb[te].std()))
big = mv > np.quantile(mv, .8); print("top-20%% disagreement: base %.4f all %.4f n %d" % (base[big].mean(), ll(Y, p)[big].mean(), big.sum()))
