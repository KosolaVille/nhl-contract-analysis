import { Link } from "react-router-dom";
import type { ContractValueRow } from "../api";
import { categoryClass, money, season } from "../format";
import { Avatar, RankCell, TeamCellLink } from "./RowCells";
import { Empty } from "./Status";
import { SurplusCell } from "./SurplusCell";

export function CategoryBadge({ category }: { category: string | null }) {
  if (!category) return null;
  return <span className={`badge cat ${categoryClass(category)}`}>{category}</span>;
}

export function ValueTable({ rows, start = 1 }: { rows: ContractValueRow[]; start?: number }) {
  if (rows.length === 0) return <Empty title="No contracts match these filters">Try another position, team or rating.</Empty>;
  return (
    <div className="scroll">
      <table className="table contract-table">
        <thead>
          <tr>
            <th className="num hide-sm">#</th>
            <th className="player-col">Player</th>
            <th className="hide-sm">Pos</th>
            <th>Team</th>
            <th className="num">Cap hit</th>
            <th className="num hide-sm">Model value</th>
            <th className="num">Surplus</th>
            <th className="hide-sm">Rating</th>
            <th className="hide-sm">Term</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.contract_id}>
              <RankCell rank={start + i} />
              <td className="player-col">
                <Link to={`/players/${r.player_id}`} className="row-player">
                  <Avatar url={r.headshot_url} first={r.first_name} last={r.last_name} />
                  <span>{r.first_name} {r.last_name}</span>
                </Link>
                {r.signing_status !== "UFA" && <span className="tag">{r.signing_status}</span>}
              </td>
              <td className="hide-sm">{r.position}</td>
              <td><TeamCellLink abbrev={r.team_abbrev} /></td>
              <td className="num">{money(r.cap_hit)}</td>
              <td className="num hide-sm">{money(r.value)}</td>
              <SurplusCell surplus={r.surplus} category={r.category} />
              <td className="hide-sm"><CategoryBadge category={r.category} /></td>
              <td className="muted hide-sm">{r.length_years} y → {season(r.end_season)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
