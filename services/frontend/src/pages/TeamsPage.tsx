import { Link } from "react-router-dom";
import { getJson, useApi, type Team } from "../api";
import { Status } from "../components/Status";

export function TeamsPage() {
  const teams = useApi("teams", () => getJson<Team[]>("/teams"));
  if (!teams.data) return <Status loading={teams.loading} error={teams.error} />;
  const sorted = [...teams.data].sort((a, b) => a.name.localeCompare(b.name, "en"));
  return (
    <>
      <h1>Teams</h1>
      <section className="card">
        <ul className="team-list">
          {sorted.map((t) => (
            <li key={t.team_abbrev}>
              <Link to={`/teams/${t.team_abbrev}`}>
                {t.logo_url ? (
                  <img className="team-logo" src={t.logo_url} alt="" width={32} height={32} loading="lazy" />
                ) : (
                  <span className="team-logo" />
                )}
                <span>
                  {t.name}
                  {t.division && <small className="muted">{t.division}</small>}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
