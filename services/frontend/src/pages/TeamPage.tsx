import type { CSSProperties } from "react";
import { Link, useParams } from "react-router-dom";
import { getCached, getJson, useApi, type RosterPlayer, type Team, type TeamCap } from "../api";
import { TeamLogo } from "../components/TeamLogo";
import { accentColor, TEAM_INFO } from "../data/teamInfo";
import { ContractTable } from "../components/ContractTable";
import { Status } from "../components/Status";
import { money, season } from "../format";

export function TeamPage() {
  const { abbrev: rawAbbrev = "" } = useParams();
  const abbrev = rawAbbrev.toUpperCase();
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  const team = teams.data?.find((t) => t.team_abbrev === abbrev);
  const info = TEAM_INFO[abbrev];
  const cap = useApi(`cap:${abbrev}`, () => getJson<TeamCap>(`/teams/${abbrev}/cap`));
  const roster = useApi(`roster:${abbrev}`, () => getJson<RosterPlayer[]>(`/teams/${abbrev}/roster`));

  const upper = Number(cap.data?.salary_cap_upper ?? 0);
  const committed = Number(cap.data?.committed ?? 0);
  const usedPct = upper ? Math.min(100, (committed / upper) * 100) : 0;
  const signed = new Set(cap.data?.contracts.map((c) => c.player_id));
  const missing = roster.data?.filter((p) => !signed.has(p.player_id)) ?? [];

  return (
    <>
      <header
        className="team-hero"
        style={{ "--team": accentColor(abbrev), "--team-2": info?.secondary ?? "#7fd3ff", viewTransitionName: "team-hero" } as CSSProperties}
      >
        <TeamLogo abbrev={abbrev} url={team?.logo_url ?? null} className="team-hero-logo" />
        <div>
          <h1>{team?.name ?? abbrev}</h1>
          <p className="muted">
            {[team?.division && `${team.division} Division`, info?.arena, info?.city].filter(Boolean).join(" · ")}
          </p>
        </div>
      </header>
      <section className="card">
        <h2>Salary cap {cap.data ? season(cap.data.season_id) : ""}</h2>
        <Status loading={cap.loading} error={cap.error} />
        {cap.data && (
          <>
            <div className="capbar" aria-label={`${usedPct.toFixed(1)}% of the cap committed`}>
              <div className="capbar-used" style={{ width: `${usedPct}%` }} />
            </div>
            <p className="muted">
              Committed {money(committed)} of {money(upper)} · Space {money(cap.data.space)} ·{" "}
              {cap.data.contracts.length} approved contracts
            </p>
            <ContractTable rows={cap.data.contracts} showTeam={false} />
          </>
        )}
      </section>
      {missing.length > 0 && (
        <section className="card">
          <h2>On the roster, contract not yet approved</h2>
          <p className="muted">
            {missing.map((p, i) => (
              <span key={p.player_id}>
                {i > 0 && ", "}
                <Link to={`/players/${p.player_id}`}>{p.first_name} {p.last_name}</Link>
              </span>
            ))}
          </p>
        </section>
      )}
    </>
  );
}
