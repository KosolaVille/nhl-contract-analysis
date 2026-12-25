import type { CSSProperties } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getCached, useApi, type CapValue, type Team } from "../api";
import { EST_CAP_HIT } from "../capOutlook";
import { leaguePerDollar, median, perDollarText, sortTeams, surplusOf, teamCapValues, type SortKey, type TeamCapValue } from "../capValue";
import { CapValueChart } from "../components/CapValueChart";
import { PageSkeleton } from "../components/Status";
import { TeamLogo } from "../components/TeamLogo";
import { accentColor } from "../data/teamInfo";
import { money, moneyShort, season, signedMoneyShort } from "../format";

const POSITIONS = [["", "Whole team"], ["F", "Forwards"], ["D", "Defense"], ["G", "Goalies"]] as const;
const SORTS: [SortKey, string][] = [["perDollar", "Worth per $1"], ["surplus", "Surplus"], ["worth", "Worth"], ["paid", "Cap hits"]];

export function CapValuePage() {
  const data = useApi("cap-value", () => getCached<CapValue>("/cap-value"));
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  const [params, setParams] = useSearchParams();
  if (!data.data) return <PageSkeleton loading={data.loading} error={data.error} />;

  const position = POSITIONS.find(([k]) => k === params.get("pos"))?.[0] ?? "";
  const noEntryLevel = params.get("elc") === "0";
  const sort = SORTS.find(([k]) => k === params.get("sort"))?.[0] ?? "perDollar";
  const set = (key: string, value: string) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    }, { replace: true });

  const rows = teamCapValues(data.data.players, { position, noEntryLevel });
  const names = new Map(teams.data?.map((t) => [t.team_abbrev, t.name]));
  const logos = new Map(teams.data?.map((t) => [t.team_abbrev, t.logo_url]));
  const best = Math.max(...rows.map((r) => r.perDollar));
  const estimated = rows.reduce((s, r) => s + r.estimated, 0);

  return (
    <>
      <header className="page-head">
        <p className="eyebrow">{season(data.data.season_id)}</p>
        <h1>Value for the cap</h1>
        <p className="muted">Every team works under the same salary cap. This is how much play each one gets for the money, by the model's value of every player this season.</p>
      </header>
      <section className="card">
        <div className="card-head">
          <h2>All teams</h2>
          <div className="filters">
            <select aria-label="Players counted" value={position} onChange={(e) => set("pos", e.target.value)}>
              {POSITIONS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
            <select aria-label="Order of the table" value={sort} onChange={(e) => set("sort", e.target.value === "perDollar" ? "" : e.target.value)}>
              {SORTS.map(([k, label]) => <option key={k} value={k}>By {k === "perDollar" ? "worth per $1" : label.toLowerCase()}</option>)}
            </select>
            <label className="check">
              <input type="checkbox" checked={noEntryLevel} onChange={(e) => set("elc", e.target.checked ? "0" : "")} />
              Leave out entry-level deals
            </label>
          </div>
        </div>
        {rows.length > 0 && (
          <>
            <p className="cv-lead">
              The average team gets <strong>{perDollarText(leaguePerDollar(rows))}</strong> of play for each dollar of cap hit (the solid line).
            </p>
            <CapValueChart rows={rows} names={names} logos={logos} />
            <div className="scroll">
              <table className="table standings cv-table">
                <thead>
                  <tr>
                    <th className="num">#</th><th>Team</th><th className="pts-col">Per $1</th><th className="num">Cap hits</th>
                    <th className="num cv-worth">Worth</th><th className="num">Surplus</th><th className="cv-top">Most from</th>
                  </tr>
                </thead>
                <tbody>
                  {sortTeams(rows, sort).map((r) => (
                    <TeamRow key={r.team} r={r} name={names.get(r.team) ?? r.team} logo={logos.get(r.team) ?? null} best={best} />
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
      <section className="card prose notes">
        <h2>How to read this</h2>
        <ul>
          {rows.length > 0 && (
            <li><strong>Small gaps mean little.</strong> For a typical team here the model can be off by about {perDollarText(median(rows.map((r) => r.margin)))} per dollar either way (90% range), so teams with close numbers are about level.</li>
          )}
          <li><strong>Why most teams are above $1.</strong> The model prices players as if they were free agents. Entry-level deals and restricted free agents cost less than that, so teams with good young players do best. Leave out entry-level deals to see who does well with the contracts it negotiated.</li>
          {estimated > 0 && (
            <li><strong>{estimated === 1 ? "One player is" : `${estimated} players are`} estimated.</strong> Most are young players whose contract terms are not public. We count {money(EST_CAP_HIT)} for a contract that is not on file. A skater's worth is a rough estimate from his own play. Goalies, and skaters who have hardly played, count as worth what they cost. "Est." after a team says how many it has.</li>
          )}
          <li><strong>How it differs from the contract grade.</strong> The grade on the team pages also counts players without a contract on file, but it ranks teams by total surplus instead of worth per dollar.</li>
          <li><strong>What is not counted.</strong> Buyouts, retained salary and other cap charges for players who are no longer on the team. A few signed players in the minors are counted, so the cap hits can differ a little from the official ones.</li>
        </ul>
        <p className="source"><Link to="/methodology">How the model values a player</Link> · <Link to="/accuracy">How accurate it is</Link></p>
      </section>
    </>
  );
}

function TeamRow({ r, name, logo, best }: { r: TeamCapValue; name: string; logo: string | null; best: number }) {
  const style = { "--team": accentColor(r.team), "--p": r.perDollar / best } as CSSProperties;
  return (
    <tr style={style}>
      <td className="num rank">{r.rank}</td>
      <td>
        <Link className="team-cell" to={`/teams/${r.team}`} title={name}>
          <TeamLogo abbrev={r.team} url={logo} className="row-logo" onDark />
          <span className="tc-name">
            <span className="label-full">{name}</span>
            <span className="label-short">{r.team}</span>
            {r.estimated > 0 && <small className="muted cv-est" title={`${r.estimated} of ${r.players} players are estimates`}> {r.estimated} est.</small>}
          </span>
        </Link>
      </td>
      <td className="pts-col"><span className="pts-bar"><span className="pts-fill" /><strong>{perDollarText(r.perDollar)}</strong></span></td>
      <td className="num">{moneyShort(r.paid)}</td>
      <td className="num cv-worth">{moneyShort(r.worth)}</td>
      <td className={`num ${r.surplus >= 0 ? "pos" : "neg"}`}>{signedMoneyShort(r.surplus)}</td>
      <td className="cv-top">
        {r.top.map((p) => (
          <span key={p.player_id}>
            <Link to={`/players/${p.player_id}`}>{p.first_name[0]}. {p.last_name}</Link>{" "}
            <span className="muted">{p.estimated && "~"}{signedMoneyShort(surplusOf(p))}</span>
          </span>
        ))}
      </td>
    </tr>
  );
}
