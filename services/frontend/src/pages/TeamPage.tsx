import { Link, useParams } from "react-router-dom";
import { getJson, useApi, type RosterPlayer, type TeamCap } from "../api";
import { ContractTable } from "../components/ContractTable";
import { Status } from "../components/Status";
import { money, season } from "../format";

export function TeamPage() {
  const { abbrev = "" } = useParams();
  const cap = useApi(`cap:${abbrev}`, () => getJson<TeamCap>(`/teams/${abbrev}/cap`));
  const roster = useApi(`roster:${abbrev}`, () => getJson<RosterPlayer[]>(`/teams/${abbrev}/roster`));

  const upper = Number(cap.data?.salary_cap_upper ?? 0);
  const committed = Number(cap.data?.committed ?? 0);
  const usedPct = upper ? Math.min(100, (committed / upper) * 100) : 0;
  const signed = new Set(cap.data?.contracts.map((c) => c.player_id));
  const missing = roster.data?.filter((p) => !signed.has(p.player_id)) ?? [];

  return (
    <>
      <h1>{abbrev.toUpperCase()}</h1>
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
