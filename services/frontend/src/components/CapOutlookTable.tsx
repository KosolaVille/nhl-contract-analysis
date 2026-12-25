import { Link } from "react-router-dom";
import type { CapOutlook } from "../api";
import { cellFor, EST_CAP_HIT, groupByPosition, groupTotals, NO_ESTIMATE, spaceAfter, type Estimate } from "../capOutlook";
import { money, season } from "../format";

/** Committed cap hits per player for this season and the next ones, with totals,
 * cap space and when each player is next a free agent. `estimate` is for players without a
 * contract on file, this season only: when their deals end is not known. */
export function CapOutlookTable({ outlook, estimate }: { outlook: CapOutlook; estimate: Estimate }) {
  const ids = outlook.seasons.map((s) => s.season_id);
  const n = ids.length;
  const groups = groupByPosition(outlook.players);
  const projected = outlook.seasons.some((s) => s.cap_projected);
  return (
    <>
      <div className="scroll">
        <table className="table cap-outlook">
          <thead>
            <tr>
              <th>Player</th>
              {outlook.seasons.map((s) => <th key={s.season_id} className="num">{season(s.season_id)}</th>)}
            </tr>
          </thead>
          {groups.map((g) => (
            <tbody key={g.key}>
              <tr className="co-group">
                <th scope="rowgroup">{g.label} <span className="muted">({g.rows.length})</span></th>
                {groupTotals(g.rows, n).map((t, i) => <td key={i} className="num muted">{t ? money(t) : ""}</td>)}
              </tr>
              {g.rows.map((p) => (
                <tr key={p.player_id}>
                  <td>
                    <Link to={`/players/${p.player_id}`}><span className="co-first">{p.first_name} </span><span className="co-initial">{p.first_name ? `${p.first_name[0]}. ` : ""}</span>{p.last_name}</Link>
                    <span className="muted small"> {p.position}</span>
                    {(p.has_nmc || p.has_ntc) && <span className="co-clause" title={p.has_nmc ? "No-movement clause" : "No-trade clause"}>{p.has_nmc ? "NMC" : "NTC"}</span>}
                  </td>
                  {ids.map((_, i) => {
                    const c = cellFor(p, ids, i);
                    if (c.kind === "hit") {
                      return <td key={i} className={`num co-hit${c.last ? " co-last" : ""}`}>{money(c.capHit)}</td>;
                    }
                    if (c.kind === "free") {
                      return <td key={i} className="num"><span className={`co-fa co-${c.status.toLowerCase()}`}>{c.status}</span></td>;
                    }
                    return <td key={i} className="num" />;
                  })}
                </tr>
              ))}
            </tbody>
          ))}
          <tfoot>
            <tr>
              <th>Committed</th>
              {outlook.seasons.map((s) => <td key={s.season_id} className="num"><strong>{money(s.committed)}</strong></td>)}
            </tr>
            {estimate.n > 0 && (
              <tr>
                <th>Not on file ({estimate.n}, est.)</th>
                {ids.map((id, i) => <td key={id} className="num muted">{i === 0 ? `~${money(estimate.amount)}` : ""}</td>)}
              </tr>
            )}
            <tr>
              <th>Cap{projected ? " *" : ""}</th>
              {outlook.seasons.map((s) => (
                <td key={s.season_id} className={`num${s.cap_projected ? " muted" : ""}`}>
                  {money(s.salary_cap_upper)}{s.cap_projected ? " *" : ""}
                </td>
              ))}
            </tr>
            <tr>
              <th>Cap space</th>
              {outlook.seasons.map((s, i) => {
                const space = spaceAfter(s.space, i === 0 ? estimate : NO_ESTIMATE);
                return <td key={s.season_id} className={`num ${space === null ? "" : space >= 0 ? "pos" : "neg"}`}><strong>{money(space)}</strong></td>;
              })}
            </tr>
            <tr>
              <th>Contracts</th>
              {outlook.seasons.map((s) => <td key={s.season_id} className="num">{s.n_contracts}</td>)}
            </tr>
            <tr>
              <th>Deals ending (UFA / RFA)</th>
              {outlook.seasons.map((s) => (
                <td key={s.season_id} className="num">
                  {s.expiring_ufa || s.expiring_rfa ? <>{s.expiring_ufa} / {s.expiring_rfa}</> : <span className="muted">–</span>}
                </td>
              ))}
            </tr>
          </tfoot>
        </table>
      </div>
      <p className="source">
        Approved contracts of players on the roster now, signed extensions included. The last season of a deal is
        underlined; the next column shows whether the player is then an unrestricted (UFA) or restricted (RFA) free agent; deals with no recorded status show FA and are not counted under deals ending.
        {estimate.n > 0 && (
          <> {estimate.n} roster {estimate.n === 1 ? "player has" : "players have"} no contract on file: {money(EST_CAP_HIT)} each is
            assumed and taken off this season's cap space. Later seasons leave them out.</>
        )}
        {projected && <> * Not announced yet: the last announced cap grown {Math.round(outlook.cap_growth * 100)}% a year.</>}
      </p>
    </>
  );
}
