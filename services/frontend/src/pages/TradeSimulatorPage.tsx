import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getCached, useApi, type Team, type TradeAssets, type TradePlayer } from "../api";
import { PlayoffOdds } from "../components/PlayoffOdds";
import { Avatar } from "../components/RowCells";
import { Status } from "../components/Status";
import { TeamLogo } from "../components/TeamLogo";
import { money, signedMoneyShort } from "../format";
import {
  capState, changeTeam, contractText, describe, draftYears, evaluate, formatPieces, stepOf, ordinalRound, parsePieces, pointsOf,
  PROSPECT_LABEL, readTrade, RETAIN, verdict, writeTrade, type Piece, type Prospect, type Side, type Trade, type Verdict,
} from "../tradeSim";

type Index = 0 | 1;
const million = (v: number) => money(Math.round(v / 100_000) * 100_000);

function pieceName(p: Piece, players: Map<number, TradePlayer>): string {
  if (p.kind === "pick") return `${p.year} ${ordinalRound(p.round)}-round pick`;
  if (p.kind === "prospect") return PROSPECT_LABEL[p.grade];
  const m = players.get(p.id);
  return m ? `${m.first_name} ${m.last_name}` : "Unknown player";
}

function PieceRow({ piece, data, players, onChange, onRemove }: {
  piece: Piece; data: TradeAssets; players: Map<number, TradePlayer>; onChange: (p: Piece) => void; onRemove: () => void;
}) {
  const name = pieceName(piece, players);
  const man = piece.kind === "player" ? players.get(piece.id) : undefined;
  const points = pointsOf(piece, data, players);
  return (
    <li className="ts-piece">
      {man ? <Avatar url={man.headshot_url} first={man.first_name} last={man.last_name} /> : <span className="row-avatar row-avatar-empty" aria-hidden="true">{piece.kind === "pick" ? ordinalRound(piece.round) : "★"}</span>}
      <div className="sim-who">
        {man ? <Link to={`/players/${man.player_id}`}>{name}</Link> : <strong>{name}</strong>}
        <span className="sim-meta">
          {man ? `${man.position} · ${contractText(man, money)}` : `Counts as ${data.scale[stepOf(points ?? 0, data.scale)].label}`}
        </span>
        {man?.has_nmc && <span className="sim-meta">He has a no-movement clause, so he would have to agree.</span>}
        {man?.dear_contract && <span className="sim-meta ts-warn">His contract costs more than he is worth, so teams could pay less.</span>}
      </div>
      <button type="button" className="sim-btn on" aria-label={`Remove ${name}`} onClick={onRemove}>Remove</button>
      {man && piece.kind === "player" && (
        <div className="ts-controls">
          <label>
            <span className="cs-label">Trade value</span>
            <select value={piece.worth ?? ""} aria-label={`Trade value of ${name}`} className={points === null ? "ts-missing" : ""}
              onChange={(e) => onChange({ ...piece, worth: e.target.value === "" ? null : Number(e.target.value) })}>
              <option value="">{man.market === null ? "Choose a value" : `Our estimate: ${describe(man.market, data.scale)}`}</option>
              {data.scale.map((s, i) => <option key={s.label} value={i}>Your call: {s.label}</option>)}
            </select>
          </label>
          <label>
            <span className="cs-label">Salary kept</span>
            <select value={piece.keep} aria-label={`Part of ${name}'s salary his team keeps`} onChange={(e) => onChange({ ...piece, keep: Number(e.target.value) })}>
              {RETAIN.map((k) => <option key={k} value={k}>{k === 0 ? "None" : `${k}%`}</option>)}
            </select>
          </label>
        </div>
      )}
    </li>
  );
}

function TeamPanel({ i, trade, teams, data, players, onTeam, onPieces }: {
  i: Index; trade: Trade; teams: Team[]; data: TradeAssets; players: Map<number, TradePlayer>;
  onTeam: (abbrev: string) => void; onPieces: (change: (now: Piece[]) => Piece[]) => void;
}) {
  const [choice, setChoice] = useState("");
  const add = useRef<HTMLSelectElement>(null);
  const abbrev = trade.teams[i];
  const pieces = trade.sends[i];
  const team = teams.find((t) => t.team_abbrev === abbrev);
  const free = data.players.filter((p) => p.current_team_abbrev === abbrev && !pieces.some((x) => x.kind === "player" && x.id === p.player_id));
  useEffect(() => setChoice(""), [abbrev]);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onPieces((now) => [...now, ...parsePieces(choice)]);
    setChoice("");
  };
  return (
    <section className="card ts-team">
      <div className="ts-team-head">
        <TeamLogo abbrev={abbrev} url={team?.logo_url ?? null} className="ts-logo" onDark />
        <label>
          <span className="cs-label">Team {i + 1}</span>
          <select value={abbrev} onChange={(e) => onTeam(e.target.value)}>
            {teams.map((t) => <option key={t.team_abbrev} value={t.team_abbrev} disabled={t.team_abbrev === trade.teams[1 - i]}>{t.name}</option>)}
          </select>
        </label>
      </div>
      <h2>{team?.common_name ?? abbrev} send</h2>
      {pieces.length === 0 && <p className="muted">Nothing yet. Add players, picks or prospects below.</p>}
      <ul className="sim-list">
        {pieces.map((p, n) => (
          <PieceRow key={`${n}-${formatPieces([p]).split(/[kw]/)[0]}`} piece={p} data={data} players={players}
            onChange={(next) => onPieces((now) => now.map((x, k) => (k === n ? next : x)))}
            onRemove={() => { onPieces((now) => now.filter((_, k) => k !== n)); add.current?.focus(); }} />
        ))}
      </ul>
      <form className="ts-add" onSubmit={submit}>
        <select ref={add} value={choice} aria-label={`Add to what ${team?.name ?? abbrev} send`} onChange={(e) => setChoice(e.target.value)}>
          <option value="">Player, pick or prospect</option>
          <optgroup label="Players">
            {free.map((p) => <option key={p.player_id} value={p.player_id}>{p.first_name} {p.last_name} ({p.position}, {p.cap_hit ? money(p.cap_hit) : "no contract data"})</option>)}
          </optgroup>
          {draftYears(data.season_id).map((y) => (
            <optgroup key={y} label={`${y} draft picks`}>
              {[1, 2, 3, 4, 5, 6, 7].map((r) => <option key={r} value={`${y}.${r}`}>{y} {ordinalRound(r)}-round pick</option>)}
            </optgroup>
          ))}
          <optgroup label="Prospects not in the NHL">
            {(Object.keys(PROSPECT_LABEL) as Prospect[]).map((g) => <option key={g} value={g}>{PROSPECT_LABEL[g]}</option>)}
          </optgroup>
        </select>
        <button type="submit" className="sim-btn" disabled={!choice || pieces.length >= 12}>Add</button>
      </form>
    </section>
  );
}

function verdictText(v: Verdict, names: [string, string], sides: [Side, Side]): { title: string; text: string } {
  if (v.level === "empty") return { title: "Build a trade", text: "Add something from both teams to see who gets more." };
  if (v.level === "unpriced") {
    const who = [...sides[0].unpriced, ...sides[1].unpriced].join(", ");
    return { title: "A trade value is missing", text: `We have no trade estimate for ${who}. Choose one to get a verdict.` };
  }
  if (v.winner === null) return { title: "About even", text: "The two sides are close enough that either team could be happy." };
  const name = names[v.winner];
  return v.level === "leans"
    ? { title: `${name} get a bit more`, text: "But the estimates are too rough to be sure." }
    : { title: `${name} win this trade`, text: "The other team would probably want more before it says yes." };
}

const CAP_TEXT = {
  fits: "Fits under the cap",
  relief: "Over the cap in our data, but not because of this trade",
  over: "Does not fit under the cap",
  unknown: "Cap room not known",
};

function TeamResult({ name, abbrev, side }: { name: string; abbrev: string; side: Side }) {
  const state = capState(side);
  return (
    <div className="ts-result">
      <h3>{name}</h3>
      <p className={`ts-cap ts-${state}`} role="status">{CAP_TEXT[state]}</p>
      <dl>
        <div><dt>Cap room now</dt><dd>{side.spaceBefore === null ? "–" : signedMoneyShort(side.spaceBefore).replace("+", "")}</dd></div>
        <div><dt>After the trade</dt><dd>{side.spaceAfter === null ? "–" : signedMoneyShort(side.spaceAfter).replace("+", "")}</dd></div>
        <div><dt>Player value</dt><dd title="Change in what its players are worth this season, by our model">{side.valueKnown ? signedMoneyShort(side.value) : "–"}</dd></div>
        <div><dt>Players</dt><dd>{side.roster > 0 ? `+${side.roster}` : side.roster < 0 ? `−${-side.roster}` : "Same number"}</dd></div>
      </dl>
      <Link to={`/teams/${abbrev}`} className="small">{name} contracts</Link>
    </div>
  );
}

/** Build a trade between two teams: does it fit under the cap, and who gets more (Ville 2026-12-25).
 * The trade lives in the address, so it can be shared. */
export function TradeSimulatorPage() {
  const [params, setParams] = useSearchParams();
  const [copied, setCopied] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  const assets = useApi("trade-assets", () => getCached<TradeAssets>("/trade-assets"));
  const query = params.toString();
  useEffect(() => setCopied(false), [query]);

  const head = (
    <header className="page-head">
      <p className="eyebrow"><Link to="/trade-board">Trade board</Link></p>
      <h1>Trade simulator</h1>
      <p className="muted">
        Build a trade between two teams. See if it fits under the cap, who gets more, judged by what teams have
        paid near past deadlines, and what it does to their playoff chances.
      </p>
    </header>
  );
  if (!teams.data || !assets.data) return <>{head}<Status loading={teams.loading || assets.loading} error={teams.error ?? assets.error} lines={6} /></>;

  const data = assets.data;
  const players = new Map(data.players.map((p) => [p.player_id, p]));
  const all = [...teams.data].sort((x, y) => x.name.localeCompare(y.name));
  const codes = all.map((t) => t.team_abbrev);
  const trade = readTrade(params, data, codes);
  const [a, b] = trade.teams;
  // From the address, not from this render: two quick changes must not undo each other.
  const save = (change: (now: Trade) => Trade) =>
    setParams(writeTrade(change(readTrade(new URLSearchParams(window.location.search), data, codes))), { replace: true, preventScrollReset: true });
  const withSide = <T,>(pair: [T, T], i: Index, value: T): [T, T] => (i === 0 ? [value, pair[1]] : [pair[0], value]);
  const names = trade.teams.map((t) => all.find((x) => x.team_abbrev === t)?.common_name ?? t) as [string, string];
  const sides = evaluate(trade, data);
  const v = verdict(sides, trade.sends);
  const text = verdictText(v, names, sides);
  const [getsA, getsB] = [sides[1].points, sides[0].points];
  const total = getsA + getsB;
  const showBar = v.level !== "empty" && v.level !== "unpriced" && total > 0;
  const unknownMoney = !sides[0].moneyKnown;

  return (
    <>
      {head}
      <div className="ts-teams">
        {([0, 1] as const).map((i) => (
          <TeamPanel key={i} i={i} trade={trade} teams={all} data={data} players={players}
            onTeam={(t) => save((now) => changeTeam(now, i, t))}
            onPieces={(change) => save((now) => ({ ...now, sends: withSide(now.sends, i, change(now.sends[i])) }))} />
        ))}
      </div>

      <section className="card ts-verdict">
        <div className="card-head">
          <div aria-live="polite" aria-atomic="true">
            <h2 ref={heading} tabIndex={-1}>{text.title}</h2>
            <p className="muted">{text.text}</p>
          </div>
          {(trade.sends[0].length > 0 || trade.sends[1].length > 0) && (
            <div className="sim-actions">
              <button type="button" className="btn-link" onClick={() => navigator.clipboard?.writeText(window.location.href).then(() => setCopied(true), () => {})}>{copied ? "Link copied" : "Copy link"}</button>
              <button type="button" className="btn-link" onClick={() => { heading.current?.focus(); save((now) => ({ ...now, sends: [[], []] })); }}>Start over</button>
            </div>
          )}
        </div>
        {showBar && (
          <div className="ts-balance">
            <div className="ts-bar" role="img" aria-label={`${names[0]} receive ${Math.round((getsA / total) * 100)}% of the trade value, ${names[1]} ${Math.round((getsB / total) * 100)}%`}>
              <div className="ts-a" style={{ width: `${(getsA / total) * 100}%` }} />
              <div className="ts-b" style={{ width: `${(getsB / total) * 100}%` }} />
            </div>
            <p><span>{names[0]} receive {describe(getsA, data.scale)}</span><span>{names[1]} receive {describe(getsB, data.scale)}</span></p>
          </div>
        )}
        <div className="ts-results">
          <TeamResult name={names[0]} abbrev={a} side={sides[0]} />
          <TeamResult name={names[1]} abbrev={b} side={sides[1]} />
        </div>
        <PlayoffOdds trade={trade} names={names} players={players} />
        {unknownMoney && <p className="muted small">A player here has no contract in our data, so the simulator counts him at {money(data.no_contract_cap_hit)}.</p>}
      </section>

      <section className="card prose notes">
        <h2>How to read this</h2>
        <p>
          <strong>Trade value</strong> of a skater is the same price estimate as on the <Link to="/trade-board">trade board</Link>: what
          teams gave up for similar players in 108 trades near the last four deadlines. It looks at points, ice time, position and whether he
          can leave as a free agent this summer. One estimate can easily be off by half or double, so a gap under one and a half times counts as
          even. Players with few games have no estimate. You can set your own value for anyone.
        </p>
        <p>
          <strong>Goalies</strong> are priced from 27 goalie trades since the summer of 2022, by how much they play and how their save percentage
          compares with the league's. Only the picks and prospects that came back are counted, not the players, and picks the seller added count against it. The
          trade board does not price goalies. With so few trades behind it, treat a
          goalie's value as rougher than a skater's.
        </p>
        <p>
          The value does not know a player's age, how long his contract runs or salary his team keeps. We tried contract length and pay, and the
          estimates did not get closer to what teams really paid. Players under 24 have often brought back more in summer trades than their value here. A pile of small pieces adds up on paper, but teams
          rarely give a star for it. Picks count the same whichever team they come from, and we do not know which picks a team has already traded.
        </p>
        <p>
          <strong>Cap room</strong> is this season's room, about {million(data.no_contract_cap_hit)} assumed for each player without a contract in our data. Buyouts, salary kept in earlier trades and
          relief for injured players are not counted. Near the deadline a team can often fit more, because only the rest of the season counts.
          <strong> Player value</strong> is the change in what the team's players are worth on the ice over a full season, by our model (<Link to="/methodology">how it works</Link>).
        </p>
        <p>
          <strong>Playoff chance</strong> comes from playing the rest of the season thousands of times with our <Link to="/games">game
          forecasts</Link>, as if the trade were made today. We tested the
          chances on six past seasons, at Christmas, in late January and at the deadline: teams we gave a 70 to 90% chance made it 80% of the
          time, and teams under 10% made it 5% of the time. Some settings were chosen on the same seasons, so this flatters the model a little.
        </p>
        <p>
          The range shows how unsure we are about the players and about how much a lineup matters: four times in five the change should fall inside
          it. In past seasons results did move when lineups changed, injuries included, but how much is known only roughly. Picks and
          prospects do not count here, because they help later. We assume a traded player is healthy and plays if he usually gets more ice time than the last man in the lineup, and
          that a call-up fills an empty place. New goalies share the games by their last ten starts. Our tests could not show that a new goalie changes a team's results over the rest of a season, so his range includes no effect at all.
        </p>
      </section>
    </>
  );
}
