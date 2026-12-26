import { Link, useSearchParams } from "react-router-dom";
import { getCached, getJson, useApi, type ContractValueRow, type CurrentContract, type ModelInfo, type Team } from "../api";
import { ContractTable } from "../components/ContractTable";
import { MoversTeaser } from "../components/MoverList";
import { PaidOffTeaser } from "../components/PayMeter";
import { NhlMap } from "../components/NhlMap";
import { PayValueChart } from "../components/PayValueChart";
import { PlayerSearch } from "../components/PlayerSearch";
import { Status } from "../components/Status";
import { ValueTable } from "../components/ValueTable";
import { Avatar } from "../components/RowCells";
import { SurplusBadge } from "../components/SurplusCell";
import { paintStyle } from "../data/teamInfo";
import { categoryClass } from "../format";
import { countAbove, isHighlighted, type Highlight } from "../payValue";

type Tab = "best" | "worst" | "cap";
const POSITION_LABEL: Record<string, string> = { F: "Forwards", D: "Defense", G: "Goalies" };

export type View = "contract" | "projection" | "season" | "to_date";
const VIEWS: { id: View; label: string; title: string }[] = [
  { id: "contract", label: "Whole contract", title: "The whole contract: seasons played as they happened, the rest projected with the aging curve, per season" },
  { id: "projection", label: "Projection", title: "Full-season projection: this season blended with the last three" },
  { id: "season", label: "This season", title: "Only this season's own play, at its pace, against this season's cap hit" },
  { id: "to_date", label: "Contract so far", title: "The seasons played under this contract, as they happened, per season" },
];
const CATEGORIES = ["Bargain", "Good value", "Fair", "Overpay", "Dead money"];
const SIZES = [25, 50, 100];
const TABS: { id: Tab; label: string }[] = [
  { id: "best", label: "Best value" },
  { id: "worst", label: "Worst value" },
  { id: "cap", label: "Biggest cap hits" },
];

export function Home() {
  // Every list setting lives in the URL, so "back" from a player page and shared links keep them.
  const [params, setParams] = useSearchParams();
  const pick = <T extends string>(key: string, allowed: readonly T[], fallback: T): T => {
    const v = params.get(key) as T | null;
    return v && allowed.includes(v) ? v : fallback;
  };
  const tab = pick<Tab>("tab", ["best", "worst", "cap"], "best");
  const view = pick<View>("view", VIEWS.map((v) => v.id), "contract");
  const size = SIZES.includes(Number(params.get("top"))) ? Number(params.get("top")) : 25;
  const position = pick("pos", ["", "F", "D", "G"], "");
  const team = params.get("team") ?? "";
  const category = pick("rating", ["", ...CATEGORIES], "");
  const status = pick("signed", ["", "UFA", "RFA"], "");
  const includeElc = params.get("elc") === "1";
  const set = (key: string, value: string | number | boolean) => {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        const v = typeof value === "boolean" ? (value ? "1" : "") : String(value);
        const isDefault = v === "" || (key === "tab" && v === "best") || (key === "view" && v === "contract") || (key === "top" && v === "25");
        if (isDefault) next.delete(key);
        else next.set(key, v);
        return next;
      },
      { replace: true, preventScrollReset: true },
    );
  };
  const setTab = (v: Tab) => set("tab", v);
  const setView = (v: View) => set("view", v);
  const setSize = (v: number) => set("top", v);
  const setPosition = (v: string) => set("pos", v);
  const setTeam = (v: string) => set("team", v);
  const setCategory = (v: string) => set("rating", v);
  const setStatus = (v: string) => set("signed", v);
  const setIncludeElc = (v: boolean) => set("elc", v);
  const filtered = Boolean(position || team || category || status || includeElc);
  const clearFilters = () =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const k of ["pos", "team", "rating", "signed", "elc"]) next.delete(k);
        return next;
      },
      { replace: true, preventScrollReset: true },
    );
  const model = useApi("model", () => getCached<ModelInfo>("/model"));
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));

  const valueKey = tab === "cap" ? null : `values:${view}:${size}:${tab}:${position}:${team}:${category}:${status}:${includeElc}`;
  const values = useApi(valueKey, () =>
    getJson<ContractValueRow[]>("/values", {
      order: tab,
      position: position || undefined,
      team: team || undefined,
      category: category || undefined,
      signing_status: status || undefined,
      include_elc: includeElc,
      limit: size,
      view,
    }),
  );
  const capKey = tab === "cap" ? `contracts:${size}:${position}:${includeElc}` : null;
  const contracts = useApi(capKey, () =>
    getJson<CurrentContract[]>("/contracts", { position: position || undefined, include_elc: includeElc, limit: size }),
  );

  return (
    <>
      <section className="hero">
        <div className="hero-top">
        <div className="hero-text">
          <h1>Is that contract worth it?</h1>
          <p className="muted">Stats and cap hits for every NHL player, and a value estimate for every skater and goalie contract. Pick a team on the map or search a player.</p>
          <PlayerSearch />
        </div>
        <Spotlight />
        </div>
        <NhlMap />
      </section>

      <section className="card qz-teaser">
        <div>
          <h2>Beat the model</h2>
          <p className="muted">Five real contracts a day, no names. Can you guess the price better than our model?</p>
        </div>
        <Link className="qz-go" to="/quiz">Play today's five</Link>
      </section>

      <PayVsValue
        view={view}
        highlight={{ position, team, category, status }}
        includeElc={includeElc}
        teams={teams.data ?? []}
        set={set}
        filtered={Boolean(position || team || category || status)}
        onClear={clearFilters}
        sharesList={tab !== "cap"}
      />

      <MoversTeaser />

      <PaidOffTeaser />

      <section className="card" id="rankings" tabIndex={-1}>
        <div className="card-head">
          <div className="tabs" role="tablist">
            {TABS.map((t) => (
              <button key={t.id} className={`tab ${tab === t.id ? "active" : ""}`} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}>
                {t.label}
              </button>
            ))}
          </div>
          <div className="filters">
            {tab !== "cap" && (
              <div className="segmented" role="radiogroup" aria-label="Value view">
                {VIEWS.map((v) => (
                  <button key={v.id} role="radio" aria-checked={view === v.id} title={v.title} className={view === v.id ? "active" : ""} onClick={() => setView(v.id)}>
                    {v.label}
                  </button>
                ))}
              </div>
            )}
            <select value={size} onChange={(e) => setSize(Number(e.target.value))} aria-label="List size">
              {SIZES.map((n) => (
                <option key={n} value={n}>Top {n}</option>
              ))}
            </select>
            <select value={position} onChange={(e) => setPosition(e.target.value)} aria-label="Position">
              <option value="">All positions</option>
              <option value="F">Forwards</option>
              <option value="D">Defense</option>
              <option value="G">Goalies</option>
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
                  {CATEGORIES.map((c) => <option key={c}>{c}</option>)}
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
            <ListSummary count={contracts.loading ? undefined : contracts.data?.length} size={size} parts={["Current cap hits", POSITION_LABEL[position] ?? "", includeElc ? "Incl. ELC" : ""]} filtered={Boolean(position || includeElc)} onClear={clearFilters} />
            <Status loading={contracts.loading} error={contracts.error} />
            {contracts.data && <ContractTable rows={contracts.data} />}
          </>
        ) : (
          <>
            <ListSummary
              count={values.loading ? undefined : values.data?.length}
              size={size}
              parts={[
                VIEWS.find((v) => v.id === view)!.label,
                team && (teams.data?.find((t) => t.team_abbrev === team)?.name ?? team),
                POSITION_LABEL[position] ?? "",
                category,
                status,
                includeElc ? "Incl. ELC" : "",
              ]}
              filtered={filtered}
              onClear={clearFilters}
              model={model.data}
            />
            <Status loading={values.loading} error={values.error} />
            {values.data && <ValueTable rows={values.data} view={view} />}
            <p className="source">
              {view === "season"
                ? "Ranked by this season's own play at its pace, minus this season's cap hit. Players who have played under a quarter of their usual ice time are left out (too early). "
                : view === "contract"
                  ? "Ranked by surplus per season over the whole contract: seasons played as they happened, the rest projected. "
                  : view === "to_date"
                  ? "Ranked by surplus per season over the seasons played under the contract, as they happened. Contracts that began this season are left out. "
                  : "Ranked by this season's surplus: projected value minus cap hit. "}
              Ratings compare each player with his own position.{" "}
              <Link to="/methodology">How the model works</Link>
            </p>
          </>
        )}
      </section>
    </>
  );
}

/** Every valued contract in one chart. It shares its settings with the ranking below: what the
 * list filters to, the chart highlights. */
function PayVsValue({ view, highlight, includeElc, teams, set, filtered, onClear, sharesList }: {
  view: View;
  highlight: Highlight;
  includeElc: boolean;
  teams: Team[];
  set: (key: string, value: string) => void;
  filtered: boolean;
  onClear: () => void;
  /** False on the cap hit list, which has no team or rating filter. */
  sharesList: boolean;
}) {
  const all = useApi(`values:all:${view}:${includeElc}`, () =>
    getJson<ContractValueRow[]>("/values", { view, include_elc: includeElc, limit: 1000 }),
  );
  const lit = (all.data ?? []).filter((r) => isHighlighted(r, highlight));
  const teamName = highlight.team && (teams.find((t) => t.team_abbrev === highlight.team)?.name ?? highlight.team);
  const parts = [teamName, POSITION_LABEL[highlight.position], highlight.category, highlight.status].filter(Boolean);
  return (
    <section className="card" aria-labelledby="pay-value-title">
      <div className="card-head">
        <h2 id="pay-value-title">Pay vs. value</h2>
        <div className="filters">
          <div className="segmented" role="radiogroup" aria-label="Value view">
            {VIEWS.map((v) => (
              <button key={v.id} role="radio" aria-checked={view === v.id} title={v.title} className={view === v.id ? "active" : ""} onClick={() => set("view", v.id)}>
                {v.label}
              </button>
            ))}
          </div>
          <select value={highlight.team} onChange={(e) => set("team", e.target.value)} aria-label="Highlight a team">
            <option value="">All teams</option>
            {[...teams].sort((a, b) => a.name.localeCompare(b.name)).map((t) => (
              <option key={t.team_abbrev} value={t.team_abbrev}>{t.name}</option>
            ))}
          </select>
          <select value={highlight.position} onChange={(e) => set("pos", e.target.value)} aria-label="Highlight a position">
            <option value="">All positions</option>
            <option value="F">Forwards</option>
            <option value="D">Defense</option>
            <option value="G">Goalies</option>
          </select>
        </div>
      </div>
      <p className="muted">Each dot is a contract. Above the line the player is worth more than the cap hit, below it less. Pick a dot to open the player.</p>
      <Status loading={all.loading && !all.data} error={all.error} lines={8} />
      {all.data && (
        <>
          <div className="list-summary">
            <p aria-live="polite">
              <strong>{lit.length} {lit.length === 1 ? "contract" : "contracts"}</strong>
              {parts.map((p) => <span key={p}> · {p}</span>)}
              {lit.length > 0 && <span> · {countAbove(lit)} above the line</span>}
              {filtered && <button type="button" className="btn-link" onClick={onClear}>Clear filters</button>}
            </p>
          </div>
          <PayValueChart rows={all.data} highlight={highlight} view={view} stale={all.loading} />
          <div className="pv-legend" role="group" aria-label="Highlight a rating">
            {CATEGORIES.map((c) => (
              <button key={c} type="button" className={categoryClass(c)} aria-pressed={highlight.category === c} onClick={() => set("rating", highlight.category === c ? "" : c)}>
                <span className="pv-key" aria-hidden="true" />{c}
              </button>
            ))}
          </div>
          <p className="source">
            {includeElc ? "" : "Entry-level deals are left out. "}{sharesList && "The filters here also apply to the ranking below."}
          </p>
        </>
      )}
    </section>
  );
}

/** "25 contracts · Whole contract · Edmonton · Defense", a Clear button and the model's build facts. */
function ListSummary({ count, size, parts, filtered, onClear, model }: {
  count?: number;
  size: number;
  parts: (string | false)[];
  filtered: boolean;
  onClear: () => void;
  model?: ModelInfo;
}) {
  return (
    <div className="list-summary">
      <p aria-live="polite">
        {count !== undefined && <strong>{count >= size ? `Top ${size}` : `${count} ${count === 1 ? "contract" : "contracts"}`}</strong>}
        {parts.filter(Boolean).map((p, i) => <span key={i}> · {p}</span>)}
        {filtered && <button type="button" className="btn-link" onClick={onClear}>Clear filters</button>}
      </p>
      {model && (
        <p className="muted small">
          Model updated {new Date(model.built_at).toLocaleDateString("en-US", { month: "short", day: "numeric" })} · {model.n_valued} contracts valued (skaters and goalies)
        </p>
      )}
    </div>
  );
}

/** The five best whole-contract values, in the hero, so the ranking shows on the first screen. */
function Spotlight() {
  const top = useApi("values:spotlight", () =>
    getJson<ContractValueRow[]>("/values", { order: "best", view: "contract", include_elc: false, limit: 5 }),
  );
  return (
    <aside className="spotlight" aria-label="Best value contracts">
      <div className="spotlight-head">
        <h2>Best value right now</h2>
        <span className="muted small">Whole contract, per season</span>
      </div>
      <Status loading={top.loading} error={top.error} lines={5} />
      {top.data && (
        <ol>
          {top.data.map((r, i) => (
            <li key={r.contract_id} className="paint" style={paintStyle(r.team_abbrev)}>
              <span className={`rank-chip rank-${i + 1}`}>{i + 1}</span>
              <Link to={`/players/${r.player_id}?view=contract`} className="row-player">
                <Avatar url={r.headshot_url} first={r.first_name} last={r.last_name} />
                <span>{r.first_name} {r.last_name}</span>
              </Link>
              <span className="small">{r.team_abbrev}</span>
              <SurplusBadge surplus={r.surplus} />
            </li>
          ))}
        </ol>
      )}
      <a className="spotlight-more" href="#rankings" onClick={(e) => {
        e.preventDefault();
        const el = document.getElementById("rankings");
        const smooth = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        el?.scrollIntoView({ behavior: smooth ? "smooth" : "auto" });
        el?.focus({ preventScroll: true });
      }}>
        Full ranking ↓
      </a>
    </aside>
  );
}
