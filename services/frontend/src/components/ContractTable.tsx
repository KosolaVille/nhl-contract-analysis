import { Link } from "react-router-dom";
import type { ContractValueRow, CurrentContract } from "../api";
import { money, season, signedMoney } from "../format";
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
      <table className="table">
        <thead>
          <tr>
            <th>Player</th>
            <th>Pos</th>
            {showTeam && <th>Team</th>}
            <th className="num">Cap hit</th>
            <th className="num">% of cap</th>
            <th>Term</th>
            <th>Expires</th>
            {values && (
              <>
                <th className="num">Model value</th>
                <th className="num">Surplus</th>
                <th>Rating</th>
              </>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((c) => {
            const v = values?.get(c.contract_id);
            return (
              <tr key={c.contract_id}>
                <td>
                  <Link to={`/players/${c.player_id}`}>{c.first_name} {c.last_name}</Link>
                  {c.signing_status !== "UFA" && <span className="tag">{c.signing_status}</span>}
                </td>
                <td>{c.position}</td>
                {showTeam && <td>{c.team_abbrev ? <Link to={`/teams/${c.team_abbrev}`}>{c.team_abbrev}</Link> : "–"}</td>}
                <td className="num">{money(c.cap_hit)}</td>
                <td className="num">{c.cap_hit_pct_now ? `${Number(c.cap_hit_pct_now).toFixed(2)}%` : "–"}</td>
                <td>{c.length_years} y</td>
                <td>{season(c.end_season)} {c.expiry_status ?? ""}</td>
                {values && (
                  v ? (
                    <>
                      <td className="num">{money(v.value)}</td>
                      <td className={`num ${Number(v.surplus) >= 0 ? "pos" : "neg"}`}>{signedMoney(v.surplus)}</td>
                      <td><CategoryBadge category={v.category} /></td>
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
