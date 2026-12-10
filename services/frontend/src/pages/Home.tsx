import { useState } from "react";
import { Link } from "react-router-dom";
import { getCached, getJson, useApi, type ContractValueRow, type CurrentContract, type Team } from "../api";
import { ContractTable } from "../components/ContractTable";
import { NhlMap } from "../components/NhlMap";
import { PlayerSearch } from "../components/PlayerSearch";
import { Status } from "../components/Status";
import { ValueTable } from "../components/ValueTable";

type Tab = "best" | "worst" | "cap";
const TABS: { id: Tab; label: string }[] = [
  { id: "best", label: "Best value" },
  { id: "worst", label: "Worst value" },
  { id: "cap", label: "Biggest cap hits" },
];

export function Home() {
  const [tab, setTab] = useState<Tab>("best");
  const [position, setPosition] = useState("");
  const [team, setTeam] = useState("");
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [includeElc, setIncludeElc] = useState(false);
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));

  const valueKey = tab === "cap" ? null : `values:${tab}:${position}:${team}:${category}:${status}:${includeElc}`;
  const values = useApi(valueKey, () =>
    getJson<ContractValueRow[]>("/values", {
      order: tab,
      position: position || undefined,
      team: team || undefined,
      category: category || undefined,
      signing_status: status || undefined,
      include_elc: includeElc,
      limit: 25,
    }),
  );
  const capKey = tab === "cap" ? `contracts:${position}:${includeElc}` : null;
  const contracts = useApi(capKey, () =>
    getJson<CurrentContract[]>("/contracts", { position: position || undefined, include_elc: includeElc, limit: 25 }),
  );

  return (
    <>
      <section className="hero">
        <div className="hero-text">
          <h1>Is that contract worth it?</h1>
          <p className="muted">Stats, cap hits and a contract value estimate for every NHL player. Pick a team on the map or search a player.</p>
          <PlayerSearch />
        </div>
        <NhlMap />
      </section>

      <section className="card">
        <div className="card-head">
          <div className="tabs" role="tablist">
            {TABS.map((t) => (
              <button key={t.id} className={`tab ${tab === t.id ? "active" : ""}`} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}>
                {t.label}
              </button>
            ))}
          </div>
          <div className="filters">
            <select value={position} onChange={(e) => setPosition(e.target.value)} aria-label="Position">
              <option value="">All skaters</option>
              <option value="F">Forwards</option>
              <option value="D">Defense</option>
            </select>
            {tab !== "cap" && (
              <>
                <select value={team} onChange={(e) => setTeam(e.target.value)} aria-label="Team">
                  <option value="">All teams</option>
                  {[...(teams.data ?? [])].sort((a, b) => a.name.localeCompare(b.name)).map((t) => (
                    <option key={t.team_abbrev} value={t.team_abbrev}>{t.name}</option>
                  ))}
                </select>
                <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Rating">
                  <option value="">All ratings</option>
                  <option>Bargain</option>
                  <option>Good value</option>
                  <option>Fair</option>
                  <option>Overpay</option>
                  <option>Dead money</option>
                </select>
                <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Signed as">
                  <option value="">UFA + RFA</option>
                  <option value="UFA">UFA</option>
                  <option value="RFA">RFA</option>
                </select>
              </>
            )}
            <label className="check">
              <input type="checkbox" checked={includeElc} onChange={(e) => setIncludeElc(e.target.checked)} /> Show ELC
            </label>
          </div>
        </div>
        {tab === "cap" ? (
          <>
            <Status loading={contracts.loading} error={contracts.error} />
            {contracts.data && <ContractTable rows={contracts.data} />}
          </>
        ) : (
          <>
            <Status loading={values.loading} error={values.error} />
            {values.data && <ValueTable rows={values.data} />}
            <p className="source">
              Ranked by this season's surplus: model value minus cap hit. Ratings compare each player with his own position.{" "}
              <Link to="/methodology">How the model works</Link>
            </p>
          </>
        )}
      </section>
    </>
  );
}
