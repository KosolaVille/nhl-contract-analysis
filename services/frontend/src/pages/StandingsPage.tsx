import { Link } from "react-router-dom";
import { getJson, useApi, type Standing } from "../api";
import { Status } from "../components/Status";

export function StandingsPage() {
  const rows = useApi("standings", () => getJson<Standing[]>("/standings"));
  if (!rows.data) return <Status loading={rows.loading} error={rows.error} />;
  const byDivision = Map.groupBy(rows.data, (r) => r.division ?? "Other");
  return (
    <>
      <h1>Standings</h1>
      <div className="grid-2">
        {[...byDivision.entries()].sort().map(([division, list]) => (
          <section key={division} className="card">
            <h2>{division}</h2>
            <table className="table">
              <thead>
                <tr><th>Team</th><th className="num">GP</th><th className="num">W</th><th className="num">L</th><th className="num">OTL</th><th className="num">PTS</th><th className="num">GF</th><th className="num">GA</th></tr>
              </thead>
              <tbody>
                {list.sort((a, b) => (b.points ?? 0) - (a.points ?? 0)).map((r) => (
                  <tr key={r.team_abbrev}>
                    <td><Link to={`/teams/${r.team_abbrev}`}>{r.name}</Link></td>
                    <td className="num">{r.games_played}</td><td className="num">{r.wins}</td><td className="num">{r.losses}</td>
                    <td className="num">{r.ot_losses}</td><td className="num strong">{r.points}</td>
                    <td className="num">{r.goals_for}</td><td className="num">{r.goals_against}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        ))}
      </div>
    </>
  );
}
