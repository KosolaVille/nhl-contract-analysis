import { Link } from "react-router-dom";
import type { ContractValueRow } from "../api";
import { categoryClass, money, season, signedMoney } from "../format";
import { Empty } from "./Status";

export function CategoryBadge({ category }: { category: string | null }) {
  if (!category) return null;
  return <span className={`badge cat ${categoryClass(category)}`}>{category}</span>;
}

export function ValueTable({ rows, start = 1 }: { rows: ContractValueRow[]; start?: number }) {
  if (rows.length === 0) return <Empty title="No contracts match these filters">Try another position, team or rating.</Empty>;
  return (
    <div className="scroll">
      <table className="table">
        <thead>
          <tr>
            <th className="num">#</th>
            <th>Player</th>
            <th>Pos</th>
            <th>Team</th>
            <th className="num">Cap hit</th>
            <th className="num">Model value</th>
            <th className="num">Surplus</th>
            <th>Rating</th>
            <th>Term</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.contract_id}>
              <td className="num muted">{start + i}</td>
              <td>
                <Link to={`/players/${r.player_id}`}>{r.first_name} {r.last_name}</Link>
                {r.signing_status !== "UFA" && <span className="tag">{r.signing_status}</span>}
              </td>
              <td>{r.position}</td>
              <td>{r.team_abbrev ? <Link to={`/teams/${r.team_abbrev}`}>{r.team_abbrev}</Link> : "–"}</td>
              <td className="num">{money(r.cap_hit)}</td>
              <td className="num">{money(r.value)}</td>
              <td className={`num ${Number(r.surplus) >= 0 ? "pos" : "neg"}`}>{signedMoney(r.surplus)}</td>
              <td><CategoryBadge category={r.category} /></td>
              <td className="muted">{r.length_years} y → {season(r.end_season)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
