import { useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import type { CapOutlook, ContractValueRow } from "../api";
import { barsOf, byCapHit, seasonFrom, timelineLength } from "../contractTimeline";
import { categoryClass, moneyShort, season } from "../format";

const SHOWN = 14;
const RATINGS = ["Bargain", "Good value", "Fair", "Overpay", "Dead money"] as const;

/** A team's contracts over the coming seasons: a thicker bar costs more, a longer one lasts longer,
    and the colour says whether the deal is worth it. */
export function ContractTimeline({ outlook, values }: { outlook: CapOutlook; values: ContractValueRow[] }) {
  const [all, setAll] = useState(false);
  const first = outlook.seasons[0].season_id;
  const n = timelineLength(outlook.players, first, outlook.seasons.length);
  const players = byCapHit(outlook.players);
  const byPlayer = new Map(values.map((v) => [v.player_id, v]));
  const top = Number(players[0]?.cap_hits.find((h) => h !== null) ?? 1);
  return (
    <div className="tl" style={{ "--n": n } as CSSProperties}>
      <p className="muted tl-lead">A thicker bar costs more, a longer bar lasts longer. The colour says whether the contract is worth it.</p>
      <div className="tl-row tl-head">
        <span className="muted">Cap used</span>
        <ol className="tl-seasons">
          {Array.from({ length: n }, (_, i) => {
            const s = outlook.seasons[i];
            const used = s?.salary_cap_upper ? Number(s.committed) / Number(s.salary_cap_upper) : null;
            return (
              <li key={i}>
                {used !== null && <span className="tl-cap" aria-hidden="true"><i style={{ height: `${Math.min(100, used * 100)}%` }} /></span>}
                <strong>{season(seasonFrom(first, i)).slice(2, 4)}<span className="tl-to">{season(seasonFrom(first, i)).slice(4)}</span></strong>
                <span className="muted">{used === null ? "" : `${Math.round(used * 100)}%`}</span>
              </li>
            );
          })}
        </ol>
      </div>
      <ul>
        {(all ? players : players.slice(0, SHOWN)).map((p) => {
          const bars = barsOf(p, first, n, byPlayer.get(p.player_id));
          return (
            <li key={p.player_id} className="tl-row">
              <span className="tl-name">
                <Link to={`/players/${p.player_id}`}>{p.last_name}</Link>
                <span>{moneyShort(bars[0]?.capHit)}</span>
              </span>
              <span className="tl-track">
                {bars.map((b, i) => (
                  <span
                    key={b.from}
                    className={`tl-bar ${b.category ? categoryClass(b.category) : "tl-unrated"} ${b.goesOn ? "tl-on" : ""}`}
                    style={{ gridColumn: `${b.from + 1} / ${b.to + 2}`, "--h": b.capHit / top } as CSSProperties}
                  >
                    <span className="visually-hidden">
                      {moneyShort(b.capHit)} a season through {b.goesOn ? season(p.end_season) : season(seasonFrom(first, b.to))}, {b.category ?? "not rated"}
                    </span>
                    {i > 0 && b.to > b.from && <span aria-hidden="true">{moneyShort(b.capHit)}</span>}
                    {i === bars.length - 1 && !b.goesOn && p.expiry_status && <span className="tl-fa">{p.expiry_status}</span>}
                  </span>
                ))}
              </span>
            </li>
          );
        })}
      </ul>
      {players.length > SHOWN && (
        <button type="button" className="btn-link" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "Show the biggest only" : `Show all ${players.length} contracts`}
        </button>
      )}
      <ul className="tl-legend">
        {RATINGS.map((r) => <li key={r}><i className={categoryClass(r)} />{r}</li>)}
        <li><i className="tl-unrated" />Not rated yet</li>
      </ul>
      <p className="source">UFA and RFA at the end of a bar: the player is then an unrestricted or a restricted free agent.</p>
    </div>
  );
}
