import { Link } from "react-router-dom";
import type { PlayerValue } from "../api";
import { explainValue, type ViewId } from "../explain";
import { factorLabel, money, num, season } from "../format";

/** Display only: a common rule of thumb (the model's GOALS_PER_WIN). */
const GOALS_PER_WIN = 6;

const NO_VALUE: Record<string, string> = {
  goalie: "No goalie value yet: the goalie model has not passed its backtest, or he has no NHL goalie history.",
  no_history: "Not enough NHL data yet to value this contract.",
  no_contract: "No approved contract for this season yet.",
};

export function ValueCard({ v, view }: { v: PlayerValue; view?: ViewId }) {
  if (v.status !== "valued") {
    return (
      <section className="card">
        <h2>Contract value</h2>
        <p className="muted">{NO_VALUE[v.status]}</p>
      </section>
    );
  }
  const goalie = v.position_group === "G";
  const picked = view && view !== "projection" ? v.views[view] : undefined;
  const [, ...reasons] = explainValue(v, view);
  // The bars show the picked view's goals, the same ones the sentences name.
  const factors = picked?.factors ?? v.factors;
  const maxFactor = Math.max(...factors.map(([, g]) => Math.abs(g)), 0.1);
  const period =
    picked?.view === "season" ? "at this season's pace"
    : picked?.view === "to_date" ? `total over ${num(picked.seasons, Number(picked.seasons) % 1 ? 1 : 0)} seasons`
    : `${v.season_id ? season(v.season_id) : "season"} projection`;
  return (
    <section className="card">
      <h2>What the value comes from</h2>
      {/* The page's head already gives the verdict and the amounts. */}
      {reasons.length > 0 && <p className="explain">{reasons.join(" ")}</p>}
      <h3 className="sub">
        What drives it <span className="muted">({goalie ? "goals saved above replacement, by shot danger" : factors.some(([k]) => k === "role") ? "goals above replacement; his minutes count as the goals they are paid like" : "goals above replacement"}, {period})</span>
      </h3>
      <ul className="factors">
        {factors.map(([k, g]) => (
          <li key={k}>
            <span className="factor-name">{factorLabel(k)}</span>
            <span className="factor-bar">
              <span className={g >= 0 ? "fb-pos" : "fb-neg"} style={{ width: `${(Math.abs(g) / maxFactor) * 100}%` }} />
            </span>
            <span className="num factor-val">{g >= 0 ? "+" : "−"}{Math.abs(g).toFixed(1)}</span>
          </li>
        ))}
      </ul>
      <p className="small muted">
        {picked && <>{num(picked.gar, 1)} goals above replacement a season in this view. </>}
        {v.season_id ? season(v.season_id) : "This season"} projection: {num(v.projected_gar, 1)} goals above replacement (90% range {num(v.gar_low, 1)} to {num(v.gar_high, 1)})
        {goalie && <>, about {num(Number(v.projected_gar) / GOALS_PER_WIN, 1)} wins</>}.
        Market estimate {money(v.market_estimate)}
        {v.rfa_saving !== null && Number(v.rfa_saving) > 0 && <> · RFA status saved about {money(v.rfa_saving)}</>}
        {v.rfa_saving !== null && Number(v.rfa_saving) < 0 && <> · RFA deals cost about {money(-Number(v.rfa_saving))} more in this fit</>}.{" "}
        <Link to="/methodology">How this works</Link>
      </p>
      {v.realized_gar !== null && (
        <p className="small muted">
          This season so far {num(v.realized_gar, 1)} goals above replacement{v.games_played ? <> in {v.games_played} games (82-game pace {num((Number(v.realized_gar) / v.games_played) * 82, 1)})</> : null}
          {v.realized_gar_raw !== null && Math.abs(Number(v.realized_gar_raw) - Number(v.realized_gar)) >= 0.05 && <>, luck evened out; {num(v.realized_gar_raw, 1)} raw, as in the season chart</>}.
          {v.season_progress && <> {Math.round(Number(v.season_progress) * 100)}% of the season is played.</>}
          {!v.views.season && <> Too early to judge him on this season alone.</>}
        </p>
      )}
    </section>
  );
}

export function BreakEvenTable({ v }: { v: PlayerValue }) {
  if (v.status !== "valued" || v.breakeven.length === 0) return null;
  const stat = (r: Record<string, number>, k: string, d = 0) => (r[k] === undefined ? "–" : Math.max(0, Number(r[k])).toFixed(d));
  return (
    <section className="card">
      <div className="card-head">
        <h2>What it takes to earn this contract</h2>
        <p className="muted small">
          {v.success_pct !== null
            ? <><strong className="text">{Number(v.success_pct).toFixed(0)}%</strong> of similar players reached this level (n={v.n_comparables})</>
            : <>Too few comparables{v.n_comparables ? ` (n=${v.n_comparables})` : ""}</>}
          {" · "}
          {v.payback_season ? <>Expected to pay off from {season(v.payback_season)}</> : <>Not expected to pay off on the current path</>}
        </p>
      </div>
      <div className="scroll">
        <table className="table">
          <thead>
            <tr>
              <th>Season</th>
              <th className="num">Cap</th>
              <th className="num">Needs GAR</th>
              <th className="num">Expected GAR</th>
              <th className="num">Needs P</th>
              <th className="num">Exp. P</th>
              <th className="num">Needs G</th>
              <th className="num">Needs A</th>
              <th className="num">Needs TOI/GP</th>
            </tr>
          </thead>
          <tbody>
            {v.breakeven.map((y) => {
              const ok = Number(y.expected_gar) >= Number(y.breakeven_gar);
              return (
                <tr key={y.season_id}>
                  <td>{season(y.season_id)}</td>
                  <td className="num">{money(y.cap)}</td>
                  <td className="num">{num(y.breakeven_gar, 1)}</td>
                  <td className={`num ${ok ? "pos" : "neg"}`}>{num(y.expected_gar, 1)}</td>
                  <td className="num">{stat(y.required, "points")}</td>
                  <td className="num">{stat(y.expected, "points")}</td>
                  <td className="num">{stat(y.required, "goals")}</td>
                  <td className="num">{stat(y.required, "assists")}</td>
                  <td className="num">{stat(y.required, "toi_per_game_min", 1)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="source">Points, goals and assists are the season totals that typically come with that GAR. Future caps: official, then +5% a year. Expected path follows how earlier players' value changed with age.</p>
    </section>
  );
}
