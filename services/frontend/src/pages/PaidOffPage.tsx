import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getCached, useApi, type PaidOff, type Team } from "../api";
import { NONE_DATED, PaidOffList, PayMeter } from "../components/PayMeter";
import { Avatar, TeamCellLink } from "../components/RowCells";
import { Empty, PageSkeleton } from "../components/Status";
import { moneyShort, season } from "../format";
import { day, filtered, latest, line, nextUp, summary } from "../paidOff";

const STANDINGS = [["", "Everyone"], ["paid", "Paid off"], ["coming", "On the way"], ["short", "Falling short"]] as const;
const POSITIONS = [["", "All positions"], ["F", "Forwards"], ["D", "Defense"], ["G", "Goalies"]] as const;
const PAGE = 40;

/** Whose play this season has already been worth his whole season's pay (Ville 2026-12-26). */
export function PaidOffPage() {
  const data = useApi("paid-off", () => getCached<PaidOff>("/paid-off"));
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  const [params, setParams] = useSearchParams();
  const [shown, setShown] = useState(PAGE);
  if (!data.data) return <PageSkeleton loading={data.loading} error={data.error} />;
  const d = data.data;
  const pick = (key: string, options: readonly (readonly [string, string])[]) => options.find(([k]) => k === params.get(key))?.[0] ?? "";
  const filter = { position: pick("pos", POSITIONS), standing: pick("is", STANDINGS), team: teams.data?.find((t) => t.team_abbrev === params.get("team"))?.team_abbrev ?? "" };
  const set = (key: string, value: string) => {
    setShown(PAGE);
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    }, { replace: true, preventScrollReset: true });
  };
  const rows = filtered(d.players, filter);

  return (
    <>
      <header className="page-head">
        <p className="eyebrow">{season(d.season_id)}</p>
        <h1>Paid off</h1>
        <p className="muted">
          A good contract pays for itself before the season is over. This is the day each player's own play has been worth
          his whole season's pay.
        </p>
      </header>
      {d.players.length === 0 ? (
        <section className="card"><Empty title="Too early in the season">The first players appear once they have played enough for the model to judge this season.</Empty></section>
      ) : (
        <>
          <section className="card">
            <div className="card-head">
              <h2>Latest and next</h2>
            </div>
            <p className="muted">{summary(d)}{d.as_of && ` Games through ${day(d.as_of)}.`}</p>
            <div className="mv-two">
              <PaidOffList title="Latest to pay off" rows={latest(d.players, 8)} progress={d.season_progress} empty={NONE_DATED} />
              <PaidOffList title="Next up" rows={nextUp(d.players, 8)} progress={d.season_progress} empty="Nobody is close right now." />
            </div>
          </section>
          <section className="card">
            <div className="card-head">
              <h2>All players</h2>
              <div className="filters">
                <select aria-label="Standing" value={filter.standing} onChange={(e) => set("is", e.target.value)}>
                  {STANDINGS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
                </select>
                <select aria-label="Position" value={filter.position} onChange={(e) => set("pos", e.target.value)}>
                  {POSITIONS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
                </select>
                <select aria-label="Team" value={filter.team} onChange={(e) => set("team", e.target.value)}>
                  <option value="">All teams</option>
                  {[...(teams.data ?? [])].sort((a, b) => a.name.localeCompare(b.name)).map((t) => <option key={t.team_abbrev} value={t.team_abbrev}>{t.name}</option>)}
                </select>
              </div>
            </div>
            {rows.length === 0 ? <Empty title="No players here">Try another filter.</Empty> : (
              <div className="scroll">
                <table className="table pm-table">
                  <thead>
                    <tr><th>Player</th><th className="hide-sm">Team</th><th className="num">Pay</th><th className="num hide-sm">Earned</th><th className="pm-col">Share of pay</th><th className="hide-sm">Standing</th></tr>
                  </thead>
                  <tbody>
                    {rows.slice(0, shown).map((p) => (
                      <tr key={p.contract_id}>
                        <td>
                          <span className="pm-name">
                            <Avatar url={p.headshot_url} first={p.first_name} last={p.last_name} />
                            <Link to={`/players/${p.player_id}?view=season`}>{p.first_name} {p.last_name}</Link>
                          </span>
                        </td>
                        <td className="hide-sm"><TeamCellLink abbrev={p.current_team_abbrev} /></td>
                        <td className="num">{moneyShort(p.cap_hit)}</td>
                        <td className="num hide-sm">{moneyShort(p.earned)}</td>
                        <td className="pm-col"><PayMeter p={p} progress={d.season_progress} /><small className="pm-line muted">{line(p)}</small></td>
                        <td className="hide-sm">{line(p)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {rows.length > shown && <button type="button" className="btn-ghost pm-more" onClick={() => setShown((n) => n + PAGE * 2)}>Show more ({rows.length - shown} left)</button>}
          </section>
        </>
      )}
      <section className="card prose notes">
        <h2>How to read this</h2>
        <ul>
          <li><strong>What earned means.</strong> The model puts a price on a player's own play this season, as if it went on for a full season. We count the part of the season that has been played. Past seasons do not help him here.</li>
          <li><strong>Missed games add next to nothing.</strong> The pay runs for the whole season, so an injured player falls behind. All he gets is his share of the league minimum.</li>
          <li><strong>The line on the bar</strong> is the share of the season played. A bar past the line means he is ahead of his pay.</li>
          {d.tracked_since && <li><strong>Why some have no date.</strong> We have followed this night by night since {day(d.tracked_since)}. Those who passed before that, or on a night when the model or its prices changed, show no day. A date can be a day off, because the update starts while the evening's games are still on.</li>}
          <li><strong>Once paid off, he stays paid off.</strong> A few poor games can lower what the model thinks he has earned, but the day stands. If a change to the model or its prices puts him back under the line, he has to pass it again.</li>
          <li><strong>The biggest stars.</strong> The league limits one player's pay to 20% of the cap, and the value stops there too, so the very best earn a little slower here than they do on the ice.</li>
          <li><strong>Who is missing.</strong> Entry-level deals, because a rule sets their pay, players with too little ice time this season (under a quarter of his usual full season), and those without a contract on file.</li>
        </ul>
        <p className="source"><Link to="/methodology">How the model values a player</Link> · <Link to="/accuracy">How accurate it is</Link></p>
      </section>
    </>
  );
}
