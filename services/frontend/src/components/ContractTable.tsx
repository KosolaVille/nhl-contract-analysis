import { Link } from "react-router-dom";
import type { CurrentContract } from "../api";
import { money, season } from "../format";

export function ContractTable({ rows, showTeam = true }: { rows: CurrentContract[]; showTeam?: boolean }) {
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
          <th>Value</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((c) => (
          <tr key={c.contract_id}>
            <td><Link to={`/players/${c.player_id}`}>{c.first_name} {c.last_name}</Link></td>
            <td>{c.position}</td>
            {showTeam && <td>{c.team_abbrev ? <Link to={`/teams/${c.team_abbrev}`}>{c.team_abbrev}</Link> : "–"}</td>}
            <td className="num">{money(c.cap_hit)}</td>
            <td className="num">{c.cap_hit_pct_now ? `${Number(c.cap_hit_pct_now).toFixed(2)}%` : "–"}</td>
            <td>{c.length_years} y</td>
            <td>{season(c.end_season)} {c.expiry_status ?? ""}</td>
            <td><span className="badge badge-pending" title="The valuation model is being built">soon</span></td>
          </tr>
        ))}
      </tbody>
    </table>
    </div>
  );
}
