import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getCached, useApi, type CapOutlook, type ModelInfo, type NextContractRow } from "../api";
import {
  buildOptions, canSimulate, countUnpriced, dealLimits, formatPicks, matchesName, parseMillions, parsePicks, plan,
  ROSTER_MAX, setPick, withDeal, type Deal, type DealLimits, type Option, type Pick, type Plan,
} from "../capSimulator";
import { EST_CAP_HIT, type Estimate } from "../capOutlook";
import { money, season } from "../format";
import { talksText } from "./NextContractCard";
import { Avatar } from "./RowCells";
import { Status } from "./Status";

const PAGE = 10;

const years = (n: number) => `${n} ${n === 1 ? "year" : "years"}`;

/** The visitor's own deal for a player, when he disagrees with the model. */
function DealEditor({ option: o, limits, picked, onSave, onCancel }: {
  option: Option; limits: DealLimits; picked: boolean; onSave: (deal: Deal | null) => void; onCancel: () => void;
}) {
  const [text, setText] = useState(String(Math.round(o.aav / 1000) / 1000));
  const [term, setTerm] = useState(Math.min(o.term, limits.maxTerm));
  const [failed, setFailed] = useState(false);
  const errorId = `deal-error-${o.row.player_id}`;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const aav = parseMillions(text, limits);
    if (aav === null) setFailed(true);
    else onSave({ aav, term });
  };
  return (
    <form className="sim-edit" aria-label={`Your deal for ${o.row.first_name} ${o.row.last_name}`} onSubmit={submit}
      onKeyDown={(e) => { if (e.key === "Escape") onCancel(); }}>
      <label>
        <span className="cs-label">$ million a year</span>
        <input autoFocus inputMode="decimal" autoComplete="off" value={text} aria-invalid={failed} aria-describedby={failed ? errorId : undefined}
          onFocus={(e) => e.target.select()} onChange={(e) => { setText(e.target.value); setFailed(false); }} />
      </label>
      <label>
        <span className="cs-label">Length</span>
        <select value={term} onChange={(e) => setTerm(Number(e.target.value))}>
          {Array.from({ length: limits.maxTerm }, (_, i) => <option key={i + 1} value={i + 1}>{years(i + 1)}</option>)}
        </select>
      </label>
      <button type="submit" className="sim-btn sim-save">{picked ? "Save deal" : o.own ? "Re-sign at this" : "Sign at this"}</button>
      {o.model && <button type="button" className="btn-link" onClick={() => onSave(null)}>Use model: {money(o.model.aav)} × {o.model.term}</button>}
      <button type="button" className="btn-link" onClick={onCancel}>Cancel</button>
      {failed && <p className="sim-error" id={errorId} role="alert">Enter {(limits.min / 1e6).toString()} to {(limits.max / 1e6).toString()}: the league minimum and the most one player can get.</p>}
    </form>
  );
}

function PlayerRow({ option: o, limits, picked, onToggle, onDeal }: {
  option: Option; limits: DealLimits; picked: boolean; onToggle: () => void; onDeal: (deal: Deal | null) => void;
}) {
  const [editing, setEditing] = useState(false);
  const price = useRef<HTMLButtonElement>(null);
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
      <button type="button" ref={price} data-price={r.player_id} className="sim-price" aria-expanded={editing} title="Set your own deal"
        aria-label={`${name}: ${money(o.aav)} for ${years(o.term)}${o.basis === "custom" ? ", your deal" : o.basis === "deserved" ? ", deserved price" : ""}. Set your own deal`} onClick={() => setEditing(!editing)}>
        <strong>{money(o.aav)}</strong>
        <span className="sim-meta">
          {years(o.term)}
          {o.basis === "custom" && <span className="sim-yours"><span className="sim-dot"> · </span>your deal</span>}
          {o.basis === "deserved" && <span title="No likely price for him: this is what his play deserves"> · deserved</span>}
        </span>
      </button>
      <button type="button" data-player={r.player_id} className={`sim-btn${picked ? " on" : ""}`} aria-label={`${verb} ${name}`} onClick={() => { setEditing(false); onToggle(); }}>{verb}</button>
      {editing && (
        <DealEditor option={o} limits={limits} picked={picked}
          onSave={(deal) => { setEditing(false); onDeal(deal); }}
          onCancel={() => { setEditing(false); price.current?.focus(); }} />
      )}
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
        <div className="seg-est" style={width(p.estimated)} />
        <div className="seg-own" style={width(p.own)} />
        <div className="seg-market" style={width(p.market)} />
        {over && <div className="sim-cap-mark" style={{ left: `${(p.cap / scale) * 100}%` }} />}
      </div>
      <ul className="sim-legend">
        <li><i className="seg-committed" />Under contract <b>{money(p.committed)}</b></li>
        {p.estimated > 0 && <li><i className="seg-est" />No contract data (est.) <b>~{money(p.estimated)}</b></li>}
        <li><i className="seg-own" />Re-signed <b>{money(p.own)}</b></li>
        <li><i className="seg-market" />Free agents <b>{money(p.market)}</b></li>
        <li className="sim-cap">Cap <b>{money(p.cap)}</b></li>
      </ul>
    </div>
  );
}

/** Next summer on the team's books: re-sign its own expiring players and sign free agents at the
 * likely price, and see the cap space left. The picks live in the address, so a plan can be shared. */
export function CapSimulator({ outlook, estimate }: { outlook: CapOutlook; estimate: Estimate }) {
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState("");
  const [position, setPosition] = useState("");
  const [shown, setShown] = useState(PAGE);
  // A picked free agent moves to another list and the header buttons can disappear: keep the
  // keyboard focus on the player, or on the heading, instead of losing it.
  const section = useRef<HTMLElement>(null);
  const focusNext = useRef<string | null>(null);
  const sim = params.get("sim");
  useEffect(() => {
    const to = focusNext.current;
    focusNext.current = null;
    if (to === null) return;
    const target = section.current?.querySelector<HTMLElement>(to);
    target?.focus({ preventScroll: true });
  }, [sim]);
  const model = useApi("model", () => getCached<ModelInfo>("/model"));
  const fas = useApi("sim-free-agents", () =>
    Promise.all((["UFA", "RFA"] as const).map((s) =>
      getCached<NextContractRow[]>(`/next-contracts?status=${s}&order=likely&limit=200`))).then((r) => r.flat()),
  );
  const loading = model.loading || fas.loading;
  const error = model.error ?? fas.error;
  if (loading || error) return <section className="card cap-sim" id="cap-simulator" data-section><h2>Cap simulator</h2><Status loading={loading} error={error} /></section>;

  const next = outlook.seasons[1];
  if (!fas.data?.length || !canSimulate(outlook, model.data?.season_id)) return null;
  const picks = parsePicks(sim);
  const cap = Number(next.salary_cap_upper);
  const options = buildOptions(fas.data, outlook);
  const priced = (o: Option) => withDeal(o, picks.find((k) => k.id === o.row.player_id)?.deal, cap);
  const own = options.own.map(priced);
  const market = options.market.map(priced);
  const unpriced = countUnpriced(outlook, own);
  const isPicked = (o: Option) => picks.some((k) => k.id === o.row.player_id);
  const p = plan(outlook, [...own, ...market].filter(isPicked), estimate);
  if (!p) return null;

  const save = (list: Pick[], focus: string) => {
    if (formatPicks(list) === sim) {
      // The same deal again: nothing re-renders from the address, so move the focus here.
      section.current?.querySelector<HTMLElement>(focus)?.focus({ preventScroll: true });
      return;
    }
    focusNext.current = focus;
    setParams(
      (prev) => {
        const q = new URLSearchParams(prev);
        if (list.length) q.set("sim", formatPicks(list));
        else q.delete("sim");
        return q;
      },
      { replace: true, preventScrollReset: true },
    );
  };
  const row = (o: Option) => {
    const id = o.row.player_id;
    return (
      <PlayerRow key={id} option={o} limits={dealLimits(cap, o.own)} picked={isPicked(o)}
        onToggle={() => save(isPicked(o) ? picks.filter((k) => k.id !== id) : [...picks, { id, deal: null }], `[data-player="${id}"]`)}
        onDeal={(deal) => save(setPick(picks, { id, deal }), `[data-price="${id}"]`)} />
    );
  };
  const signed = market.filter(isPicked);
  const found = market.filter((o) => !isPicked(o) && (!position || o.row.position_group === position) && matchesName(o.row, query));
  const year = Math.floor(next.season_id / 10000);

  return (
    <section className="card cap-sim" id="cap-simulator" data-section ref={section}>
      <div className="card-head">
        <h2 tabIndex={-1}>Cap simulator: summer {year}</h2>
        <div className="sim-actions">
          {own.some((o) => !isPicked(o)) && (
            <button type="button" className="btn-link" onClick={() => save([...picks, ...own.filter((o) => !isPicked(o)).map((o) => ({ id: o.row.player_id, deal: null }))], "h2")}>Re-sign everyone</button>
          )}
          {picks.length > 0 && <button type="button" className="btn-link" onClick={() => save([], "h2")}>Start over</button>}
        </div>
      </div>
      <p className="muted sim-intro">
        Be the general manager for {season(next.season_id)}: re-sign your own players and add free agents, each at the deal he
        will likely get, and see what is left under the cap. Disagree with the model? Pick a price to set your own deal.
      </p>
      <Summary p={p} seasonId={next.season_id} />
      <p className="sim-positions muted small">
        {p.positions.map((g) => `${g.n} ${g.key === "D" || g.n !== 1 ? g.label.toLowerCase() : g.label.toLowerCase().slice(0, -1)}`).join(" · ")} signed for {season(next.season_id)}{estimate.n > 0 && `, plus ${estimate.n} without contract data`}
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
        Prices are the model's likely deals unless marked “your deal”: same team for your own players, new team for free agents, and one price for
        both for goalies. A player without a likely price gets the deal he deserves, marked “deserved”. They are estimates,
        and stars are the hardest to guess. A skater's one-year deal at 35 or older includes performance bonuses. Other teams' restricted free agents are left out, because their teams can match an offer.
        {estimate.n > 0 && (
          <> {estimate.n} {estimate.n === 1 ? "player" : "players"} on the roster {estimate.n === 1 ? "has" : "have"} no contract on
            file: the simulator assumes {estimate.n === 1 ? "he stays" : "they stay"} at {money(EST_CAP_HIT)}{estimate.n === 1 ? "" : " each"}. A young star due a new deal would cost much more.</>
        )}{" "}
        Buyouts and salary kept in trades are not counted.
        {next.cap_projected && <> The {season(next.season_id)} cap is not announced yet; this is an estimate.</>}{" "}
        <Link to="/methodology#next-contract">How the prices are made</Link>
      </p>
    </section>
  );
}
