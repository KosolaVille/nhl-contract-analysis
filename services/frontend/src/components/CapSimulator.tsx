import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getCached, useApi, type CapOutlook, type ModelInfo, type NextContractRow } from "../api";
import { buildOptions, canSimulate, countUnpriced, matchesName, parseIds, plan, ROSTER_MAX, toggleId, type Option, type Plan } from "../capSimulator";
import { money, season } from "../format";
import { talksText } from "./NextContractCard";
import { Avatar } from "./RowCells";
import { Status } from "./Status";

const PAGE = 10;

function PlayerRow({ option: o, picked, onToggle }: { option: Option; picked: boolean; onToggle: () => void }) {
  const { row: r } = o;
  const name = `${r.first_name} ${r.last_name}`;
  const verb = picked ? "Remove" : o.own ? "Re-sign" : "Sign";
  return (
    <li className={`sim-row${picked ? " picked" : ""}`}>
      <Avatar url={r.headshot_url} first={r.first_name} last={r.last_name} />
      <div className="sim-who">
        <Link to={`/players/${r.player_id}`}>{name}</Link>
        {r.likely_reported && <span className="tag" title={talksText(r.likely_reported)}>Talks</span>}
        <span className="sim-meta">
          {[r.position, o.own ? r.fa_status : r.team_abbrev, r.age && `${Math.floor(Number(r.age))} y`].filter(Boolean).join(" · ")}
          <span className="sim-now"> · now {money(r.current_cap_hit)}</span>
        </span>
      </div>
      <div className="sim-price">
        <strong>{money(o.aav)}</strong>
        <span className="sim-meta">
          {o.term} {o.term === 1 ? "year" : "years"}
          {o.basis === "deserved" && <span title="No likely price for him: this is what his play deserves"> · deserved</span>}
        </span>
      </div>
      <button type="button" data-player={r.player_id} className={`sim-btn${picked ? " on" : ""}`} aria-label={`${verb} ${name}`} onClick={onToggle}>{verb}</button>
    </li>
  );
}

function Summary({ p, seasonId }: { p: Plan; seasonId: number }) {
  const scale = Math.max(p.cap, p.total);
  const over = p.space < 0;
  const width = (v: number) => ({ width: `${(v / scale) * 100}%` });
  return (
    <div className="sim-summary">
      <div className="sim-headline" aria-live="polite" aria-atomic="true">
        <span><span className="cs-label">{over ? "Over the cap" : "Cap space left"}</span><strong className={over ? "neg" : "pos"}>{money(Math.abs(p.space))}</strong></span>
        <span><span className="cs-label">Roster</span><strong>{p.roster} <span className="muted">/ {ROSTER_MAX}</span></strong></span>
        <span><span className="cs-label">Per open spot</span><strong>{money(p.perSpot)}</strong></span>
      </div>
      <div className="sim-bar" role="img" aria-label={`${money(p.total)} of the ${money(p.cap)} cap used in ${season(seasonId)}`}>
        <div className="seg-committed" style={width(p.committed)} />
        <div className="seg-own" style={width(p.own)} />
        <div className="seg-market" style={width(p.market)} />
        {over && <div className="sim-cap-mark" style={{ left: `${(p.cap / scale) * 100}%` }} />}
      </div>
      <ul className="sim-legend">
        <li><i className="seg-committed" />Under contract <b>{money(p.committed)}</b></li>
        <li><i className="seg-own" />Re-signed <b>{money(p.own)}</b></li>
        <li><i className="seg-market" />Free agents <b>{money(p.market)}</b></li>
        <li className="sim-cap">Cap <b>{money(p.cap)}</b></li>
      </ul>
    </div>
  );
}

/** Next summer on the team's books: re-sign its own expiring players and sign free agents at the
 * likely price, and see the cap space left. The picks live in the address, so a plan can be shared. */
export function CapSimulator({ outlook, noContract }: { outlook: CapOutlook; noContract: number }) {
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState("");
  const [position, setPosition] = useState("");
  const [shown, setShown] = useState(PAGE);
  // A picked free agent moves to another list and the header buttons can disappear: keep the
  // keyboard focus on the player, or on the heading, instead of losing it.
  const section = useRef<HTMLElement>(null);
  const focusNext = useRef<number | "heading" | null>(null);
  const picks = params.get("sim");
  useEffect(() => {
    const to = focusNext.current;
    focusNext.current = null;
    if (to === null) return;
    const target = section.current?.querySelector<HTMLElement>(to === "heading" ? "h2" : `[data-player="${to}"]`);
    target?.focus({ preventScroll: true });
  }, [picks]);
  const model = useApi("model", () => getCached<ModelInfo>("/model"));
  const fas = useApi("sim-free-agents", () =>
    Promise.all((["UFA", "RFA"] as const).map((s) =>
      getCached<NextContractRow[]>(`/next-contracts?status=${s}&order=likely&limit=200`))).then((r) => r.flat()),
  );
  const loading = model.loading || fas.loading;
  const error = model.error ?? fas.error;
  if (loading || error) return <section className="card cap-sim" id="cap-simulator"><h2>Cap simulator</h2><Status loading={loading} error={error} /></section>;

  const next = outlook.seasons[1];
  if (!fas.data?.length || !canSimulate(outlook, model.data?.season_id)) return null;
  const { own, market } = buildOptions(fas.data, outlook);
  const unpriced = countUnpriced(outlook, own);
  const ids = parseIds(picks);
  const isPicked = (o: Option) => ids.includes(o.row.player_id);
  const p = plan(outlook, [...own, ...market].filter(isPicked));
  if (!p) return null;

  const save = (list: number[], focus: number | "heading") => {
    focusNext.current = focus;
    setParams(
      (prev) => {
        const q = new URLSearchParams(prev);
        if (list.length) q.set("sim", list.join(","));
        else q.delete("sim");
        return q;
      },
      { replace: true, preventScrollReset: true },
    );
  };
  const row = (o: Option) => (
    <PlayerRow key={o.row.player_id} option={o} picked={isPicked(o)} onToggle={() => save(toggleId(ids, o.row.player_id), o.row.player_id)} />
  );
  const signed = market.filter(isPicked);
  const found = market.filter((o) => !isPicked(o) && (!position || o.row.position_group === position) && matchesName(o.row, query));
  const year = Math.floor(next.season_id / 10000);

  return (
    <section className="card cap-sim" id="cap-simulator" ref={section}>
      <div className="card-head">
        <h2 tabIndex={-1}>Cap simulator: summer {year}</h2>
        <div className="sim-actions">
          {own.some((o) => !isPicked(o)) && (
            <button type="button" className="btn-link" onClick={() => save([...new Set([...ids, ...own.map((o) => o.row.player_id)])], "heading")}>Re-sign everyone</button>
          )}
          {ids.length > 0 && <button type="button" className="btn-link" onClick={() => save([], "heading")}>Start over</button>}
        </div>
      </div>
      <p className="muted sim-intro">
        Be the general manager for {season(next.season_id)}: re-sign your own players and add free agents, each at the deal he
        will likely get, and see what is left under the cap.
      </p>
      <Summary p={p} seasonId={next.season_id} />
      <p className="sim-positions muted small">
        {p.positions.map((g) => `${g.n} ${g.key === "D" || g.n !== 1 ? g.label.toLowerCase() : g.label.toLowerCase().slice(0, -1)}`).join(" · ")} signed for {season(next.season_id)}
      </p>
      <div className="sim-cols">
        <div>
          <h3>Own expiring contracts</h3>
          {own.length ? <ul className="sim-list">{own.map(row)}</ul> : <p className="muted">No expiring players to re-sign.</p>}
          {unpriced > 0 && <p className="muted small">{unpriced} more expiring {unpriced === 1 ? "contract has" : "contracts have"} no price from the model yet.</p>}
        </div>
        <div>
          <h3>Free agents from other teams</h3>
          {signed.length > 0 && <ul className="sim-list sim-signed">{signed.map(row)}</ul>}
          <div className="filters sim-filters">
            <input type="search" value={query} placeholder="Find a free agent" aria-label="Find a free agent" onChange={(e) => { setQuery(e.target.value); setShown(PAGE); }} />
            <select value={position} aria-label="Free agent position" onChange={(e) => { setPosition(e.target.value); setShown(PAGE); }}>
              <option value="">All positions</option>
              <option value="F">Forwards</option>
              <option value="D">Defense</option>
              <option value="G">Goalies</option>
            </select>
          </div>
          {found.length ? <ul className="sim-list">{found.slice(0, shown).map(row)}</ul> : <p className="muted">No free agents found.</p>}
          {found.length > shown && <button type="button" className="btn-ghost sim-more" onClick={() => setShown(shown + PAGE)}>Show more</button>}
        </div>
      </div>
      <p className="source">
        Prices are the model's likely deals: same team for your own players, new team for free agents, and one price for
        both for goalies. A player without a likely price gets the deal he deserves, marked “deserved”. They are estimates,
        and stars are the hardest to guess. A skater's one-year deal at 35 or older includes performance bonuses. Other teams' restricted free agents are left out, because their teams can match an offer.
        {noContract > 0 && (
          <> {noContract} {noContract === 1 ? "player" : "players"} on the roster {noContract === 1 ? "has" : "have"} no contract on
            file and {noContract === 1 ? "is" : "are"} not counted, so the real space may be smaller.</>
        )}{" "}
        Buyouts and salary kept in trades are not counted either.
        {next.cap_projected && <> The {season(next.season_id)} cap is not announced yet; this is an estimate.</>}{" "}
        <Link to="/methodology#next-contract">How the prices are made</Link>
      </p>
    </section>
  );
}
