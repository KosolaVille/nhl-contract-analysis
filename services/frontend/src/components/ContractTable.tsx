import { Link } from "react-router-dom";
import type { ContractValueRow, CurrentContract } from "../api";
import { money, season } from "../format";
import { ExtensionLine } from "./ExtensionLine";
import { TeamCellLink } from "./RowCells";
import { SurplusCell } from "./SurplusCell";
import { CategoryBadge } from "./ValueTable";

interface Props {
  rows: CurrentContract[];
  showTeam?: boolean;
  /** Model valuations by contract id; when given, value columns are shown. */
  values?: Map<number, ContractValueRow>;
}

export function ContractTable({ rows, showTeam = true, values }: Props) {
  if (rows.length === 0) return <p className="muted">No approved contracts yet.</p>;
  return (
    <div className="scroll">
      <table className="table contract-table">
        <thead>
          <tr>
            <th className="player-col">Player</th>
            <th className="hide-sm">Pos</th>
            {showTeam && <th>Team</th>}
            <th className="num">Cap hit</th>
            <th className="num hide-sm">% of cap</th>
            <th className="hide-sm">Term</th>
            <th className="hide-sm">Expires</th>
            {values && (
              <>
                <th className="num hide-sm">Model value</th>
                <th className="num">Surplus</th>
                <th className="hide-sm">Rating</th>
              </>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((c) => {
            const v = values?.get(c.contract_id);
            return (
              <tr key={c.contract_id}>
                <td className="player-col">
                  <Link to={`/players/${c.player_id}`}>{c.first_name} {c.last_name}</Link>
                  {c.signing_status !== "UFA" && <span className="tag">{c.signing_status}</span>}
                  <ExtensionLine extension={c.extension} phone />
                </td>
                <td className="hide-sm">{c.position}</td>
                {showTeam && <td><TeamCellLink abbrev={c.team_abbrev} /></td>}
                <td className="num">{money(c.cap_hit)}</td>
                <td className="num hide-sm">{c.cap_hit_pct_now ? `${Number(c.cap_hit_pct_now).toFixed(2)}%` : "–"}</td>
                <td className="hide-sm">{c.length_years} y</td>
                <td className="hide-sm">
                  {season(c.end_season)} {c.extension ? "" : c.expiry_status}
                  <ExtensionLine extension={c.extension} />
                </td>
                {values && (
                  v ? (
                    <>
                      <td className="num hide-sm">{money(v.value)}</td>
                      <SurplusCell surplus={v.surplus} category={v.category} />
                      <td className="hide-sm"><CategoryBadge category={v.category} /></td>
                    </>
                  ) : (
                    <td colSpan={3} className="muted small" title={c.position === "G" ? "Goalie model coming soon" : "Not enough NHL data yet"}>
                      {c.position === "G" ? "Goalie model soon" : "Not valued"}
                    </td>
                  )
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
