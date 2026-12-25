import { Link } from "react-router-dom";
import type { ContractValueRow } from "../api";
import { categoryClass, money, season } from "../format";
import { useRowMoves } from "../motion";
import { ExtensionLine } from "./ExtensionLine";
import { Avatar, RankCell, TeamCellLink } from "./RowCells";
import { Empty } from "./Status";
import { SurplusCell } from "./SurplusCell";

export function CategoryBadge({ category }: { category: string | null }) {
  if (!category) return null;
  return <span className={`badge cat ${categoryClass(category)}`}>{category}</span>;
}

/** Column labels say which period the numbers cover, so the list and the player page never disagree silently. */
const VALUE_LABEL: Record<string, [string, string]> = {
  contract: ["Value / season", "Surplus / season"],
  to_date: ["Value / season", "Surplus / season"],
  projection: ["Value this season", "Surplus this season"],
  season: ["Value at pace", "Surplus at pace"],
};

export function ValueTable({ rows, start = 1, view = "projection" }: { rows: ContractValueRow[]; start?: number; view?: string }) {
  const [valueLabel, surplusLabel] = VALUE_LABEL[view] ?? VALUE_LABEL.projection;
  const body = useRowMoves(rows);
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
            <th className="num hide-sm">{valueLabel}</th>
            <th className="num"><span className="label-full">{surplusLabel}</span><span className="label-short" aria-hidden="true">Surplus</span></th>
            <th className="hide-sm">Rating</th>
            <th className="hide-sm">Term</th>
          </tr>
        </thead>
        <tbody ref={body}>
          {rows.map((r, i) => (
            <tr key={r.contract_id} data-row={r.contract_id}>
              <RankCell rank={start + i} />
              <td className="player-col">
                <Link to={`/players/${r.player_id}?view=${view}`} className="row-player">
                  <Avatar url={r.headshot_url} first={r.first_name} last={r.last_name} />
                  <span>{r.first_name} {r.last_name}</span>
                </Link>
                {r.signing_status !== "UFA" && <span className="tag">{r.signing_status}</span>}
                <ExtensionLine extension={r.extension} phone />
              </td>
              <td className="hide-sm">{r.position}</td>
              <td><TeamCellLink abbrev={r.team_abbrev} /></td>
              <td className="num">{money(r.cap_hit)}</td>
              <td className="num hide-sm">{money(r.value)}</td>
              <SurplusCell surplus={r.surplus} category={r.category} />
              <td className="hide-sm"><CategoryBadge category={r.category} /></td>
              <td className="muted hide-sm">
                {r.length_years} y → {season(r.end_season)}
                <ExtensionLine extension={r.extension} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
