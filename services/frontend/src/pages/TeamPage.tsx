import type { CSSProperties } from "react";
import { Link, useParams } from "react-router-dom";
import { getCached, getJson, useApi, type CapOutlook, type ContractValueRow, type ModelInfo, type RosterPlayer, type Team, type TeamCap, type TeamGrade, type TeamLineup } from "../api";
import { EST_CAP_HIT, estimateMissing, spaceAfter } from "../capOutlook";
import { canSimulate } from "../capSimulator";
import { CapSimulator } from "../components/CapSimulator";
import { CategoryMix } from "../components/CategoryMix";
import { GradeBadge } from "../components/GradeBadge";
import { TeamLineupCard } from "../components/TeamLineupCard";
import { TeamLogo } from "../components/TeamLogo";
import { paintStyle, TEAM_INFO } from "../data/teamInfo";
import { CapOutlookTable } from "../components/CapOutlookTable";
import { ContractTimeline } from "../components/ContractTimeline";
import { ContractTable } from "../components/ContractTable";
import { Status } from "../components/Status";
import { money, season, signedMoney } from "../format";
import { NotFound } from "./NotFound";

function jumpTo(id: string) {
  const smooth = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const el = document.getElementById(id);
  el?.scrollIntoView({ behavior: smooth ? "smooth" : "auto" });
  const heading = el?.querySelector<HTMLElement>("h2");
  if (heading) heading.tabIndex = -1;
  heading?.focus({ preventScroll: true });
}

/** Each team gets a page of its own: straight from one team to another, the old one's contracts
 * must not show under the new name while the new ones load. */
export function TeamPage() {
  const { abbrev: raw = "" } = useParams();
  const abbrev = raw.toUpperCase();
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  if (teams.data && !teams.data.some((t) => t.team_abbrev === abbrev)) return <NotFound />;
  return <TeamView key={abbrev} abbrev={abbrev} />;
}

function TeamView({ abbrev }: { abbrev: string }) {
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  const team = teams.data?.find((t) => t.team_abbrev === abbrev);
  const info = TEAM_INFO[abbrev];
  const cap = useApi(`cap:${abbrev}`, () => getJson<TeamCap>(`/teams/${abbrev}/cap`));
  const outlook = useApi(`outlook:${abbrev}`, () => getJson<CapOutlook>(`/teams/${abbrev}/cap-outlook`));
  const roster = useApi(`roster:${abbrev}`, () => getJson<RosterPlayer[]>(`/teams/${abbrev}/roster`));
  const values = useApi(`values:${abbrev}`, () => getJson<ContractValueRow[]>(`/teams/${abbrev}/values`));
  const model = useApi("model", () => getCached<ModelInfo>("/model"));
  const grades = useApi("grades", () => getCached<TeamGrade[]>("/teams/grades"));
  const grade = grades.data?.find((g) => g.team_abbrev === abbrev);
  const valueMap = values.data ? new Map(values.data.map((v) => [v.contract_id, v])) : undefined;

  const upper = Number(cap.data?.salary_cap_upper ?? 0);
  const committed = Number(cap.data?.committed ?? 0);
  const signed = new Set(cap.data?.contracts.map((c) => c.player_id));
  const missing = (cap.data && roster.data?.filter((p) => !signed.has(p.player_id))) || [];
  const estimate = { n: missing.length, amount: missing.length * EST_CAP_HIT };
  // Space is shown only once the roster is in: without it the estimate would be missing.
  const rosterDone = !roster.loading;
  const space = cap.data && rosterDone ? spaceAfter(cap.data.space, estimate) : null;
  const pct = (v: number) => (upper ? (v / upper) * 100 : 0);
  const usedPct = Math.min(100, pct(committed));
  const estPct = Math.min(100 - usedPct, pct(estimate.amount));

  const lineup = useApi(`lineup:${abbrev}`, () => getJson<TeamLineup>(`/teams/${abbrev}/lineup`));
  const hasLineup = !lineup.data || Boolean(lineup.data.latest || lineup.data.best);
  const planned = outlook.data && outlook.data.players.length > 0 && canSimulate(outlook.data, model.data?.season_id);
  const sections = [
    ...(hasLineup ? [["lineup", "Lineup"]] : []), ["contracts", "Contracts"], ["outlook", "Coming seasons"], ...(planned ? [["cap-simulator", "Plan next summer"]] : []),
  ];

  return (
    <>
      <header
        className="paint paint-wide team-hero"
        style={{ ...paintStyle(abbrev), viewTransitionName: "team-hero" } as CSSProperties}
      >
        <span className="paint-mark" aria-hidden="true">{abbrev}</span>
        <TeamLogo abbrev={abbrev} url={team?.logo_url ?? null} className="team-hero-logo" />
        <div>
          <h1>{team?.name ?? abbrev} {grade && <GradeBadge grade={grade.grade} size="lg" />}</h1>
          <p className="muted">
            {[team?.division && `${team.division} Division`, info?.arena, info?.city].filter(Boolean).join(" · ")}
          </p>
        </div>
      </header>
      <nav className="page-jump" aria-label="On this page">
        {sections.map(([id, label]) => (
          <a key={id} href={`#${id}`} onClick={(e) => { if (e.metaKey || e.ctrlKey || e.shiftKey) return; e.preventDefault(); jumpTo(id); }}>{label}</a>
        ))}
      </nav>
      {grade && (
        <section className="card team-grade">
          <div className="tg-main">
            <GradeBadge grade={grade.grade} size="lg" />
            <div>
              <h2>Contract grade</h2>
              <p className="muted">
                #{grade.rank} of {grades.data?.length} by total surplus ·{" "}
                <span className={Number(grade.total_surplus) >= 0 ? "pos" : "neg"}>{signedMoney(grade.total_surplus)}</span> across {grade.n_valued} valued contracts
                {grade.n_estimated > 0 && <> and {grade.n_estimated === 1 ? "one player" : `${grade.n_estimated} players`} estimated without a contract on file</>}
                {grade.n_unvalued > 0 && <> ({grade.n_unvalued} without a model value yet)</>}
              </p>
            </div>
          </div>
          <CategoryMix grade={grade} />
          <dl className="tg-facts tg-extremes">
            <div>
              <dt>Best contract</dt>
              <dd>{grade.best_player_id ? <Link to={`/players/${grade.best_player_id}`}>{grade.best_name}</Link> : "–"} <span className="pos">{signedMoney(grade.best_surplus)}</span></dd>
            </div>
            <div>
              <dt>Worst contract</dt>
              <dd>{grade.worst_player_id ? <Link to={`/players/${grade.worst_player_id}`}>{grade.worst_name}</Link> : "–"} <span className="neg">{signedMoney(grade.worst_surplus)}</span></dd>
            </div>
          </dl>
          <p className="source">
            Grades compare teams with each other: A = top 6 of 32, B = 7–12, C = 13–20, D = 21–26, F = bottom 6.{" "}
            <Link to="/methodology">How the model works</Link> · <Link to="/cap-value">All teams by value for the cap</Link>
          </p>
        </section>
      )}
      {hasLineup && <TeamLineupCard abbrev={abbrev} {...lineup} />}
      <section className="card" id="contracts" data-section>
        <h2>Contracts {cap.data ? season(cap.data.season_id) : ""}</h2>
        <Status loading={cap.loading} error={cap.error} />
        {cap.data && (
          <>
            <div className="cap-summary">
              <div><span className="cs-label">Committed</span><strong>{money(committed)}</strong></div>
              <div><span className="cs-label">Cap</span><strong>{money(upper)}</strong></div>
              <div><span className="cs-label">Space</span><strong className={space === null ? "" : space >= 0 ? "pos" : "neg"}>{money(space)}</strong></div>
              <div><span className="cs-label">Contracts</span><strong>{cap.data.contracts.length}</strong></div>
            </div>
            <div className="capbar" role="img" aria-label={`${usedPct.toFixed(1)}% of the cap committed${estPct ? `, ${estPct.toFixed(1)}% estimated for players without contract data` : ""}`}>
              <div className="capbar-used" style={{ width: `${usedPct}%` }} />
              {estPct > 0 && <div className="capbar-est seg-est" style={{ width: `${estPct}%` }} />}
            </div>
            {roster.error && <p className="muted small">The roster did not load, so players without a contract on file are not counted.</p>}
            {estimate.n > 0 && space !== null && (
              <p className="muted small cap-est"><i className="seg-est" />Space includes an estimate: {money(EST_CAP_HIT)} for {estimate.n === 1 ? "one player" : `each of ${estimate.n} players`} whose contract is not on file (~{money(estimate.amount)}).</p>
            )}
            <ContractTable rows={cap.data.contracts} showTeam={false} values={valueMap} />
          </>
        )}
      </section>
      <section className="card" id="outlook" data-section>
        <h2>Coming seasons</h2>
        <Status loading={outlook.loading || !rosterDone} error={outlook.error} />
        {outlook.data && rosterDone && (outlook.data.players.length > 0
          ? (
            <>
              {!values.data && <Status loading={values.loading} error={values.error} />}
              <ContractTimeline outlook={outlook.data} values={values.data ?? []} />
              <details className="co-details">
                <summary>Every season in a table, with cap space</summary>
                <CapOutlookTable outlook={outlook.data} estimate={estimate} />
              </details>
            </>
          )
          : <p className="muted">Contracts in review.</p>)}
      </section>
      {outlook.data && rosterDone && outlook.data.players.length > 0 && (
        <CapSimulator outlook={outlook.data} estimate={estimateMissing(missing.map((p) => p.player_id), outlook.data.players, 1)} />
      )}
      {missing.length > 0 && (
        <section className="card">
          <h2>On the roster, no contract on file yet</h2>
          <p className="muted small">Mostly entry-level and depth deals whose terms were not found in public reports. Cap space counts {money(EST_CAP_HIT)} for each.</p>
          <ul className="chip-list">
            {missing.map((p) => (
              <li key={p.player_id}>
                <Link className="chip" to={`/players/${p.player_id}`}>{p.first_name} {p.last_name}</Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
