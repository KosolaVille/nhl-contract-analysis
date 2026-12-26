import type { CSSProperties } from "react";
import { Link } from "react-router-dom";
import { getCached, getJson, useApi, type PaidOff, type PaidOffPlayer } from "../api";
import { moneyShort } from "../format";
import { amounts, day, latest, line, nextUp, played, share, standing, summary, wholePct } from "../paidOff";
import { Avatar } from "./RowCells";

/** Pay earned so far as a bar that is full at the cap hit; the tick is the share of the season played. */
export function PayMeter({ p, progress }: { p: PaidOffPlayer; progress: string | null }) {
  const earned = share(p);
  const gone = progress === null ? null : Number(progress);
  const label = `Earned ${wholePct(earned)} of his season's pay${progress === null ? "" : `, ${played(progress)} of the season played`}`;
  return (
    <span className={`pm pm-${standing(p)}`} role="img" aria-label={label} title={label}>
      <span className="pm-fill" style={{ "--w": Math.min(1, earned) } as CSSProperties} />
      {gone !== null && gone < 1 && <span className="pm-tick" style={{ left: `${gone * 100}%` }} />}
    </span>
  );
}

/** A short list: who, his pay, how he stands. */
export function PaidOffList({ title, rows, progress, empty }: { title: string; rows: PaidOffPlayer[]; progress: string | null; empty: string }) {
  return (
    <div className="mv-col">
      <h3>{title}</h3>
      {rows.length === 0 && <p className="muted">{empty}</p>}
      <ol className="mv-list">
        {rows.map((p) => (
          <li key={p.contract_id}>
            <Avatar url={p.headshot_url} first={p.first_name} last={p.last_name} />
            <div className="mv-who">
              <Link to={`/players/${p.player_id}?view=season`}>{p.first_name} {p.last_name}</Link>
              <span className="muted">{[p.position, p.current_team_abbrev].filter(Boolean).join(" · ")}</span>
              <PayMeter p={p} progress={progress} />
            </div>
            <div className="mv-num">
              <strong>{moneyShort(p.cap_hit)}</strong>
              <span className="muted">{p.paid && p.paid_on ? day(p.paid_on) : line(p)}</span>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

const NONE_DATED = "The first dates appear as players pass their pay from now on.";

/** Front page: three each way. Hidden until a model run has seen this season's games. */
export function PaidOffTeaser() {
  const data = useApi("paid-off:top", () => getCached<PaidOff>("/paid-off?top=3"));
  const d = data.data;
  if (!d || d.n_players === 0) return null;
  return (
    <section className="card" aria-labelledby="paid-off-title">
      <div className="card-head">
        <h2 id="paid-off-title">Paid off</h2>
        <Link to="/paid-off">See all players</Link>
      </div>
      <p className="muted">{summary(d)}</p>
      <div className="mv-two">
        <PaidOffList title="Latest to pay off" rows={latest(d.players, 3)} progress={d.season_progress} empty={NONE_DATED} />
        <PaidOffList title="Next up" rows={nextUp(d.players, 3)} progress={d.season_progress} empty="Nobody is close right now." />
      </div>
    </section>
  );
}

/** Player page: his own meter. Nothing for entry-level deals and players who have hardly played. */
export function PaidOffCard({ playerId }: { playerId: number }) {
  const data = useApi(`paid-off:${playerId}`, () => getJson<PaidOff>("/paid-off", { player_id: playerId }));
  const d = data.data;
  const p = d?.players[0];
  if (!d || !p || p.player_id !== playerId) return null;
  return (
    <section className="card pm-card">
      <div className="card-head">
        <h2>{line(p)}</h2>
        <Link to="/paid-off">All players</Link>
      </div>
      <PayMeter p={p} progress={d.season_progress} />
      <p className="muted">
        His play this season has been worth <strong>{amounts(p)}</strong>
        {d.season_progress !== null && <>, with {played(d.season_progress)} of the season played (the line on the bar)</>}.
      </p>
    </section>
  );
}

export { NONE_DATED };
