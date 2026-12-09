import { useState } from "react";
import { getJson, useApi, type CurrentContract } from "../api";
import { ContractTable } from "../components/ContractTable";
import { NhlMap } from "../components/NhlMap";
import { PlayerSearch } from "../components/PlayerSearch";
import { Status } from "../components/Status";

const POSITIONS = [
  { value: "", label: "All" },
  { value: "F", label: "Forwards" },
  { value: "D", label: "Defense" },
  { value: "G", label: "Goalies" },
];

export function Home() {
  const [position, setPosition] = useState("");
  const [includeElc, setIncludeElc] = useState(false);
  const key = `contracts:${position}:${includeElc}`;
  const contracts = useApi(key, () =>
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
            <button className="tab active" role="tab">Biggest cap hits</button>
            <button className="tab" role="tab" disabled title="Available when the valuation model is ready">Best value</button>
            <button className="tab" role="tab" disabled title="Available when the valuation model is ready">Worst value</button>
          </div>
          <div className="filters">
            <select value={position} onChange={(e) => setPosition(e.target.value)} aria-label="Position">
              {POSITIONS.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
            </select>
            <label className="check">
              <input type="checkbox" checked={includeElc} onChange={(e) => setIncludeElc(e.target.checked)} /> Include entry-level
            </label>
          </div>
        </div>
        <Status loading={contracts.loading} error={contracts.error} />
        {contracts.data && <ContractTable rows={contracts.data} />}
      </section>
    </>
  );
}
