import type { CSSProperties } from "react";
import { Link } from "react-router-dom";
import type { PlayerCard } from "../api";
import type { CompareRow } from "../cards";
import { gameColors, MIN_LARGE_DISTANCE } from "../data/teamInfo";
import { payVerdict } from "../payVerdict";
import { Avatar } from "./RowCells";

/** Two players face to face, each in his team's colour: names on top, then every stat as bars that grow apart. */
export function Duel({ cards, rows, caption }: { cards: [PlayerCard, PlayerCard]; rows: CompareRow[]; caption: string }) {
  const [a, b] = cards;
  // Like jerseys: the first keeps his team's colour, the second changes when they clash or play on the same team.
  const { home, away } = gameColors(b.current_team_abbrev ?? "", a.current_team_abbrev ?? "", MIN_LARGE_DISTANCE);
  const colors = [home, away];
  const vars = (i: number) => ({ "--paint": colors[i].paint, "--ink": colors[i].ink }) as CSSProperties;
  return (
    <section className="duel">
      <h2 className="visually-hidden">{a.last_name} against {b.last_name}</h2>
      <div className="duel-head">
        {cards.map((c, i) => (
          <div key={c.player_id} className="duel-side" style={vars(i)}>
            <Avatar url={c.headshot_url} first={c.first_name} last={c.last_name} />
            <p>{[c.current_team_abbrev, c.season.games_played !== null && `${c.season.games_played} ${c.season.games_played === 1 ? "game" : "games"} this season`].filter(Boolean).join(" · ")}</p>
            <h3><Link to={`/players/${c.player_id}`}><span className="duel-first">{c.first_name}</span> {c.last_name}</Link></h3>
            <p className="duel-verdict">{c.surplus === null ? c.cap_hit === null ? "No contract on file" : "No contract value yet" : payVerdict(Number(c.surplus))}</p>
          </div>
        ))}
      </div>
      <table className="duel-table">
        <caption>{caption}</caption>
        <colgroup><col /><col className="duel-mid" /><col /></colgroup>
        <thead>
          <tr>
            <th scope="col"><span className="visually-hidden">{a.first_name} {a.last_name}</span></th>
            <th scope="col"><span className="visually-hidden">Stat</span></th>
            <th scope="col"><span className="visually-hidden">{b.first_name} {b.last_name}</span></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const cell = (i: number) => (
              <td className={`${r.leader === i ? "duel-lead" : ""} ${(r.raw[i] ?? 0) < 0 ? "duel-neg" : ""}`} style={vars(i)}>
                <div>
                  <span className="duel-bar" aria-hidden="true"><span style={{ width: `${r.bars[i]}%` }} /></span>
                  <span className="duel-val">{r.values[i]}{r.leader === i && <span className="visually-hidden"> leads</span>}</span>
                </div>
              </td>
            );
            return <tr key={r.label}>{cell(0)}<th scope="row">{r.title ? <abbr title={r.title}>{r.label}</abbr> : r.label}</th>{cell(1)}</tr>;
          })}
        </tbody>
      </table>
      <p className="source">Model value and surplus are per season over the whole contract. The better number is white and underlined.</p>
    </section>
  );
}
