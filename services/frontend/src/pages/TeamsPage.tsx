import { Link } from "react-router-dom";
import { getCached, getJson, useApi, type Team, type TeamGrade } from "../api";
import { GradeBadge } from "../components/GradeBadge";
import { PageSkeleton } from "../components/Status";

export function TeamsPage() {
  const teams = useApi("teams", () => getJson<Team[]>("/teams"));
  const grades = useApi("grades", () => getCached<TeamGrade[]>("/teams/grades"));
  const gradeOf = new Map((grades.data ?? []).map((g) => [g.team_abbrev, g]));
  if (!teams.data) return <PageSkeleton loading={teams.loading} error={teams.error} />;
  const sorted = [...teams.data].sort((a, b) => a.name.localeCompare(b.name, "en"));
  return (
    <>
      <header className="page-head">
        <h1>Teams</h1>
        <p className="muted">The letter grades each team's contracts against the rest of the league. Open a team for its cap table and next summer's cap room.</p>
        <p><Link className="btn-link" to="/cap-value">Who gets the most for its cap? →</Link></p>
      </header>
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
                {gradeOf.get(t.team_abbrev) && (
                  <GradeBadge grade={gradeOf.get(t.team_abbrev)!.grade} title={`Contract grade, #${gradeOf.get(t.team_abbrev)!.rank} of ${grades.data?.length}`} />
                )}
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
