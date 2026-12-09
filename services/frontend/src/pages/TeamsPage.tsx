import { Link } from "react-router-dom";
import { getJson, useApi, type Team } from "../api";
import { Status } from "../components/Status";

export function TeamsPage() {
  const teams = useApi("teams", () => getJson<Team[]>("/teams"));
  if (!teams.data) return <Status loading={teams.loading} error={teams.error} />;
  const byDivision = Map.groupBy(teams.data, (t) => t.division ?? "Other");
  return (
    <>
      <h1>Teams</h1>
      <div className="grid-4">
        {[...byDivision.entries()].sort().map(([division, list]) => (
          <section key={division} className="card">
            <h2>{division}</h2>
            <ul className="team-list">
              {list.sort((a, b) => a.name.localeCompare(b.name)).map((t) => (
                <li key={t.team_abbrev}>
                  <Link to={`/teams/${t.team_abbrev}`}>
                    {t.logo_url && <img src={t.logo_url} alt="" />} {t.name}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </>
  );
}
