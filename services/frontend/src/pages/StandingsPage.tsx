import type { CSSProperties } from "react";
import { Link } from "react-router-dom";
import { getCached, getJson, useApi, type Standing, type Team, type TeamGrade } from "../api";
import { GradeBadge } from "../components/GradeBadge";
import { PageSkeleton } from "../components/Status";
import { TeamLogo } from "../components/TeamLogo";
import { accentColor, DIVISIONS } from "../data/teamInfo";
import { withDivisionRanks, type TeamStanding } from "../standings";

/** Top three in each division make the playoffs directly; a dashed line marks the cut. */
const DIVISION_SPOTS = 3;

export function StandingsPage() {
  const rows = useApi("standings", () => getJson<Standing[]>("/standings"));
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  const grades = useApi("grades", () => getCached<TeamGrade[]>("/teams/grades"));
  if (!rows.data) return <PageSkeleton loading={rows.loading} error={rows.error} />;

  const ranked = [...withDivisionRanks(rows.data).values()];
  const logos = new Map(teams.data?.map((t) => [t.team_abbrev, t.logo_url]));
  const gradeOf = new Map(grades.data?.map((g) => [g.team_abbrev, g]));
  const maxPoints = Math.max(1, ...ranked.map((r) => r.points ?? 0));
  const known = new Set<string>(DIVISIONS);
  const divisions = [...DIVISIONS, ...new Set(ranked.map((r) => r.division ?? "Other").filter((d) => !known.has(d)))];

  return (
    <>
      <header className="page-head">
        <h1>Standings</h1>
        <p className="muted">
          Regular season by division. The dashed line marks the top {DIVISION_SPOTS}; the letter is each team's contract grade.
        </p>
      </header>
      <div className="grid-2 standings-grid">
        {divisions.map((division) => {
          const list = ranked.filter((r) => (r.division ?? "Other") === division).sort((a, b) => a.divisionRank - b.divisionRank);
          if (list.length === 0) return null;
          return (
            <section key={division} className="card standings-card">
              <h2>{division}</h2>
              <div className="scroll">
                <table className="table standings">
                  <thead>
                    <tr>
                      <th className="num">#</th><th>Team</th><th className="num">GP</th><th className="num">W</th><th className="num">L</th>
                      <th className="num">OTL</th><th className="pts-col">PTS</th><th className="num">DIFF</th>
                    </tr>
                  </thead>
                  <tbody>
                    {list.map((r) => (
                      <StandingRow key={r.team_abbrev} r={r} logo={logos.get(r.team_abbrev) ?? null} grade={gradeOf.get(r.team_abbrev)?.grade} maxPoints={maxPoints} />
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          );
        })}
      </div>
    </>
  );
}

function StandingRow({ r, logo, grade, maxPoints }: { r: TeamStanding; logo: string | null; grade?: string; maxPoints: number }) {
  const diff = (r.goals_for ?? 0) - (r.goals_against ?? 0);
  const style = { "--team": accentColor(r.team_abbrev), "--p": (r.points ?? 0) / maxPoints } as CSSProperties;
  return (
    <tr className={r.divisionRank === DIVISION_SPOTS ? "cutline" : undefined} style={style}>
      <td className="num rank">{r.divisionRank}</td>
      <td>
        <Link className="team-cell" to={`/teams/${r.team_abbrev}`} title={r.name}>
          <TeamLogo abbrev={r.team_abbrev} url={logo} className="row-logo" onDark />
          <span className="tc-name label-full">{r.name}</span>
          <span className="tc-name label-short">{r.team_abbrev}</span>
          {grade && <GradeBadge grade={grade} title={`Contract grade ${grade}`} />}
        </Link>
      </td>
      <td className="num">{r.games_played}</td><td className="num">{r.wins}</td><td className="num">{r.losses}</td><td className="num">{r.ot_losses}</td>
      <td className="pts-col"><span className="pts-bar"><span className="pts-fill" /><strong>{r.points}</strong></span></td>
      <td className={`num ${diff > 0 ? "pos" : diff < 0 ? "neg" : ""}`}>{diff > 0 ? `+${diff}` : diff}</td>
    </tr>
  );
}
