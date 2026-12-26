import { useRef, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import type { PlayerValue } from "../api";
import { explainValue, type ViewId } from "../explain";
import { categoryClass, factorLabel, money, num, season, signedMoney } from "../format";
import { useOnSeen } from "../motion";
import { CategoryBadge } from "./ValueTable";

/** Display only: a common rule of thumb (the model's GOALS_PER_WIN). */
const GOALS_PER_WIN = 6;

const NO_VALUE: Record<string, string> = {
  goalie: "No goalie value yet: the goalie model has not passed its backtest, or he has no NHL goalie history.",
  no_history: "Not enough NHL data yet to value this contract.",
  no_contract: "No approved contract for this season yet.",
};

/** The model value as a puck, shot at the red line that marks the cap hit: past the line = worth more than
 * he costs. The shaded ice is the value's 90 % interval. */
function IntervalBar({ low, high, value, capHit, category, of }: { low: number; high: number; value: number; capHit: number; category: string | null; of: string }) {
  const box = useRef<HTMLDivElement>(null);
  const phase = useOnSeen(box);
  const lo = Math.min(low, capHit);
  const hi = Math.max(high, capHit);
  const pad = Math.max((hi - lo) * 0.18, 250_000);
  const min = lo - pad;
  const max = hi + pad * 0.6;
  const at = (x: number) => `${((x - min) / (max - min)) * 100}%`;
  const capNearEnd = (capHit - min) / (max - min) > 0.7;
  return (
    <div ref={box} className={`interval puck-${phase} ${categoryClass(category)}`} role="img" aria-label={`${of} projection: model value ${money(value)}, 90% range ${money(low)} to ${money(high)}, cap hit ${money(capHit)}`}>
      <div className="interval-track" />
      <div className="interval-over" style={{ left: at(capHit) }} />
      <div className="interval-range" style={{ left: at(low), width: `calc(${at(high)} - ${at(low)})` }} />
      <div className={`interval-cap${capNearEnd ? " flip" : ""}`} style={{ left: at(capHit) }}>
        <span>Cap hit</span>
      </div>
      <div className="interval-trail" style={{ width: at(value) }} />
      <svg className="interval-puck" style={{ left: at(value) }} viewBox="0 0 34 24" width="34" height="24">
        <title>{`Model value ${money(value)}`}</title>
        <path d="M2 9v6c0 4 6.7 7 15 7s15-3 15-7V9z" />
        <ellipse cx="17" cy="9" rx="15" ry="7" />
      </svg>
      <span className="interval-label" style={{ "--at": at(low) } as CSSProperties}>{money(low)}</span>
      <span className="interval-label end" style={{ "--at": at(high) } as CSSProperties}>{money(high)}</span>
      <span className="interval-caption">90% range of the {of} projection</span>
    </div>
  );
}

/** The "This season" view: this season's own play only, at its pace (Ville 2026-12-10). */
function SeasonView({ v, active }: { v: PlayerValue; active?: boolean }) {
  if (v.realized_gar === null) return null;
  const s = v.views.season;
  return (
    <p className={`view-line${active ? " active" : ""}`}>
      <span className="so-far-label">This season only</span>{" "}
      {s ? (
        <>
          <CategoryBadge category={s.category} /> value <strong>{money(s.value)}</strong> at this pace
          <span className={Number(s.surplus) >= 0 ? "pos" : "neg"}> ({signedMoney(s.surplus)})</span>
          <span className="muted"> · {num(s.gar, 1)} GAR pace, no history</span>
        </>
      ) : (
        <span className="muted">Too early: under a quarter of his usual ice time played</span>
      )}
    </p>
  );
}

/** The "Contract so far" view: the seasons played under this contract, per season. */
function ToDateView({ v, active }: { v: PlayerValue; active?: boolean }) {
  const t = v.views.to_date;
  if (!t) return null;
  const n = Number(t.seasons);
  return (
    <p className={`view-line${active ? " active" : ""}`}>
      <span className="so-far-label">Contract so far</span>{" "}
      <CategoryBadge category={t.category} /> worth <strong>{money(t.value)}</strong> a season vs{" "}
      {money(t.cap_hit)}
      <span className={Number(t.surplus) >= 0 ? "pos" : "neg"}> ({signedMoney(t.surplus)} a season)</span>
      <span className="muted"> · {num(t.gar, 1)} GAR a season over {num(n, n % 1 ? 1 : 0)} seasons</span>
    </p>
  );
}

/** The "Whole contract" view: played seasons + the projected rest, per season. */
function ContractView({ v, active }: { v: PlayerValue; active?: boolean }) {
  const w = v.views.contract;
  if (!w) return null;
  return (
    <p className={`view-line${active ? " active" : ""}`}>
      <span className="so-far-label">Whole contract</span>{" "}
      <CategoryBadge category={w.category} /> worth <strong>{money(w.value)}</strong> a season vs{" "}
      {money(w.cap_hit)}
      <span className={Number(w.surplus) >= 0 ? "pos" : "neg"}> ({signedMoney(w.surplus)} a season)</span>
      <span className="muted"> · {num(w.seasons, 0)} seasons, 90% range {money(w.value_low)} to {money(w.value_high)}</span>
    </p>
  );
}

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
  const [verdict, ...reasons] = explainValue(v, view);
  // The bars show the picked view's goals, the same ones the sentences name.
  const factors = picked?.factors ?? v.factors;
  const maxFactor = Math.max(...factors.map(([, g]) => Math.abs(g)), 0.1);
  const period =
    picked?.view === "season" ? "at this season's pace"
    : picked?.view === "to_date" ? `total over ${num(picked.seasons, Number(picked.seasons) % 1 ? 1 : 0)} seasons`
    : `${v.season_id ? season(v.season_id) : "season"} projection`;
  return (
    <section className="card value-card">
      <div className="value-head">
        <h2>Contract value {v.season_id ? season(v.season_id) : ""}</h2>
        <span className="cat-big"><CategoryBadge category={picked?.category ?? v.category} /></span>
      </div>
      {verdict && (
        <p className="explain">
          <strong>{verdict}</strong> {reasons.join(" ")}
        </p>
      )}
      <p className="value-line">
        <span className="so-far-label">{v.season_id ? season(v.season_id) : "This season"} projection</span>{" "}
        <CategoryBadge category={v.category} /> value <strong>{money(v.value)}</strong> vs cap hit <strong>{money(v.cap_hit)}</strong>
        <span className={Number(v.surplus) >= 0 ? "pos" : "neg"}> ({signedMoney(v.surplus)})</span>
      </p>
      {v.realized_gar !== null && (
        <p className="so-far">
          <span className="so-far-label">This season so far</span>{" "}
          <strong className={Number(v.realized_gar) >= 0 ? "pos" : "neg"}>{num(v.realized_gar, 1)} GAR</strong>
          {v.realized_gar_raw !== null && Math.abs(Number(v.realized_gar_raw) - Number(v.realized_gar)) >= 0.05 && (
            <span className="muted" title="The season chart shows raw GAR. The value model evens out finishing and penalty luck, so its figure for the season so far differs.">
              {" "}(luck-adjusted; {num(v.realized_gar_raw, 1)} raw, as in the season chart)
            </span>
          )}
          {v.games_played ? <> in {v.games_played} GP (82-game pace {num((Number(v.realized_gar) / v.games_played) * 82, 1)})</> : null}
          {v.season_progress && (
            <span className="muted"> · value = full-season projection, {Math.round(Number(v.season_progress) * 100)}% of the season played</span>
          )}
        </p>
      )}
      <ContractView v={v} active={view === "contract"} />
      <SeasonView v={v} active={view === "season"} />
      <ToDateView v={v} active={view === "to_date"} />
      <IntervalBar key={`${v.contract_id}:${v.value}`} category={v.category} low={Number(v.value_low)} high={Number(v.value_high)} value={Number(v.value)} capHit={Number(v.cap_hit)} of={v.season_id ? season(v.season_id) : "season"} />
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
        Projected {num(v.projected_gar, 1)} goals above replacement (90% range {num(v.gar_low, 1)} to {num(v.gar_high, 1)})
        {goalie && <>, about {num(Number(v.projected_gar) / GOALS_PER_WIN, 1)} wins</>}.
        Market estimate {money(v.market_estimate)}
        {v.rfa_saving !== null && Number(v.rfa_saving) > 0 && <> · RFA status saved about {money(v.rfa_saving)}</>}
        {v.rfa_saving !== null && Number(v.rfa_saving) < 0 && <> · RFA deals cost about {money(-Number(v.rfa_saving))} more in this fit</>}.{" "}
        <Link to="/methodology">How this works</Link>
      </p>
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
