import { useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ApiError, getCached, useApi, type ForecastSkater, type GameForecastDetail, type Team } from "../api";
import { ChanceBar } from "../components/ChanceBar";
import { Avatar } from "../components/RowCells";
import { Empty, Status } from "../components/Status";
import { TeamLogo } from "../components/TeamLogo";
import { moneyShort } from "../format";
import {
  bench, causes, chances, dayLabel, effect, homeWin, isFinal, payroll, points, readLineups, savedLineup, savedLineups, swap, WHO, writeLineups,
  type Lineup, type Lineups, type Parts, type Who,
} from "../gameForecast";

const pay = (p: { cap_hit: string | null; value: string | null }) =>
  p.cap_hit === null ? "no contract data" : `paid ${moneyShort(p.cap_hit)}${p.value === null ? "" : `, worth ${moneyShort(p.value)}`}`;

function Effect({ value }: { value: number }) {
  // 9 points fills the bar: about what the very best skaters add.
  const width = Math.min(100, (Math.abs(value) / 0.09) * 100);
  return (
    <span className={`gm-effect ${value < -0.0005 ? "gm-minus" : ""}`}>
      <strong>{points(value)}</strong>
      <span className="gm-meter" aria-hidden="true"><span style={{ width: `${width}%` }} /></span>
    </span>
  );
}

function SwapButton({ label, open, disabled, onClick }: { label: string; open: boolean; disabled: boolean; onClick: () => void }) {
  return <button type="button" className="sim-btn gm-swap" aria-label={label} aria-expanded={open} disabled={disabled} onClick={onClick}>{open ? "Close" : "Swap"}</button>;
}

function SwapList({ name, options, onPick }: { name: string; options: { id: number; name: string; undo: boolean; move: number }[]; onPick: (id: number) => void }) {
  return (
    <ul className="gm-options" aria-label={`Players who could replace ${name}`}>
      {options.map((o) => (
        <li key={o.id}>
          <button type="button" onClick={() => onPick(o.id)}>
            {o.name}{o.undo && <span className="muted"> (undo)</span>} <span className={o.move < 0 ? "gm-down" : "gm-up"}>{points(o.move)}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function TeamLineup({ d, who, name, lineups, onLineup }: { d: GameForecastDetail; who: Who; name: string; lineups: Lineups; onLineup: (change: (now: Lineup) => Lineup) => void }) {
  const [open, setOpen] = useState<number | null>(null); // the row whose swap list is open; 0 = goalie
  const box = useRef<HTMLElement>(null);
  const side = d[who];
  const lineup = lineups[who];
  const gain = (l: Lineup) => (homeWin(d, { ...lineups, [who]: l }) - homeWin(d, lineups)) * (who === "home" ? 1 : -1);
  const pick = (row: number, change: (now: Lineup) => Lineup) => {
    onLineup(change);
    setOpen(null);
    box.current?.querySelector<HTMLElement>(`[data-row="${row}"] .gm-swap`)?.focus();
  };
  const saved = savedLineup(side);
  const start = savedLineups(d);
  const men = new Map(side.skaters.map((p) => [p.player_id, p]));
  // A swapped-in player takes the row of the man he replaces, so the list does not jump.
  const rows = saved.skaters
    .map((id, i) => ({ was: men.get(id)!, now: men.get(lineup.skaters[i])!, key: effect(d, start, who, id) }))
    .sort((a, b) => b.key - a.key);
  const goalie = side.goalies.find((g) => g.player_id === lineup.goalie);
  const total = payroll(side, lineup);
  const list = (group: ForecastSkater["group"]) => {
    const spare = bench(side, lineup, group);
    return (
      <ul className="sim-list">
        {rows.filter((r) => r.was.group === group).map(({ was, now }) => {
          const full = `${now.first_name} ${now.last_name}`;
          return (
            <li key={was.player_id} data-row={was.player_id} className={`sim-row gm-row ${now === was ? "" : "picked"}`}>
              <Avatar url={now.headshot_url} first={now.first_name} last={now.last_name} />
              <div className="sim-who">
                <Link to={`/players/${now.player_id}`}>{full}</Link>
                <span className="sim-meta">{now.position} · {pay(now)}</span>
                {now !== was && <span className="sim-meta">In for {was.first_name} {was.last_name}</span>}
              </div>
              <Effect value={effect(d, lineups, who, now.player_id)} />
              <SwapButton label={`Swap ${full}`} open={open === was.player_id} disabled={spare.length === 0} onClick={() => setOpen(open === was.player_id ? null : was.player_id)} />
              {open === was.player_id && (
                <SwapList name={full} options={spare.map((p) => ({ id: p.player_id, name: `${p.first_name} ${p.last_name}`, undo: p === was, move: gain(swap(lineup, now.player_id, p.player_id)) }))}
                  onPick={(into) => pick(was.player_id, (l) => swap(l, now.player_id, into))} />
              )}
            </li>
          );
        })}
      </ul>
    );
  };
  return (
    <section className="card gm-team" ref={box}>
      <div className="card-head">
        <h2>{name}</h2>
        <p className="muted small">
          {moneyShort(total.total)} in cap hits on the ice{total.unknown > 0 && `, ${total.unknown} without contract data`}
        </p>
      </div>
      <h3>Goalie</h3>
      <ul className="sim-list">
        <li data-row={0} className={`sim-row gm-row ${lineup.goalie === saved.goalie ? "" : "picked"}`}>
          {goalie ? <Avatar url={goalie.headshot_url} first={goalie.first_name} last={goalie.last_name} /> : null}
          <div className="sim-who">
            {goalie ? <Link to={`/players/${goalie.player_id}`}>{goalie.first_name} {goalie.last_name}</Link> : "Not known"}
            <span className="sim-meta">{goalie ? `G · ${pay(goalie)}` : ""}</span>
          </div>
          {goalie && <Effect value={effect(d, lineups, who, goalie.player_id)} />}
          <SwapButton label={`Swap the ${name} goalie`} open={open === 0} disabled={side.goalies.length < 2} onClick={() => setOpen(open === 0 ? null : 0)} />
          {open === 0 && (
            <SwapList name="the goalie" options={side.goalies.filter((g) => g !== goalie).map((g) => ({ id: g.player_id, name: `${g.first_name} ${g.last_name}`, undo: g.player_id === saved.goalie, move: gain({ ...lineup, goalie: g.player_id }) }))}
              onPick={(into) => pick(0, (l) => ({ ...l, goalie: into }))} />
          )}
        </li>
      </ul>
      <h3>Forwards</h3>
      {list("F")}
      <h3>Defence</h3>
      {list("D")}
    </section>
  );
}

const CAUSES: [keyof Parts, string, string][] = [
  ["form", "Season so far", "Shot quality, goals and results. Last season counts too, less and less"],
  ["skaters", "Skaters", "The 18 in the lineup, and how they differ from the team's usual ones"],
  ["goalies", "Goalies", "Goals saved above expected"],
  ["ice", "Home ice", "The average edge of playing at home"],
  ["rest", "Rest", "Whether a team also played the day before"],
];

/** One game: the chance to win, what each player adds and what he costs, with swaps (Ville 2026-12-25).
 * The changes live in the address, so they can be shared. */
export function GamePage() {
  const { id } = useParams();
  const valid = /^\d+$/.test(id ?? "");
  const [params, setParams] = useSearchParams();
  const [copied, setCopied] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const teams = useApi("teams", () => getCached<Team[]>("/teams"));
  const game = useApi(valid ? `game-${id}` : null, () => getCached<GameForecastDetail>(`/game-forecasts/${id}`));
  const query = params.toString();
  useEffect(() => setCopied(false), [query]);
  const eyebrow = <p className="eyebrow"><Link to="/games">Game forecasts</Link></p>;

  if (!valid || (game.error instanceof ApiError && game.error.status === 404)) {
    return <><header className="page-head">{eyebrow}<h1>No forecast</h1></header><Empty title="There is no forecast for this game">Forecasts are made for regular-season games up to seven days ahead.</Empty></>;
  }
  const d = game.data;
  // useApi keeps the old data while the next game loads; do not show one game under another's address.
  if (!d || String(d.game_id) !== id) return <><header className="page-head">{eyebrow}<h1>Game forecast</h1></header><Status loading={!game.error} error={game.error} lines={8} /></>;

  const lineups = readLineups(params, d);
  // From the address, not from this render: two quick changes must not undo each other.
  const save = (who: Who, change: (now: Lineup) => Lineup) => {
    const now = readLineups(new URLSearchParams(window.location.search), d);
    setParams(writeLineups(d, { ...now, [who]: change(now[who]) }), { replace: true, preventScrollReset: true });
  };
  const team = (abbrev: string) => teams.data?.find((t) => t.team_abbrev === abbrev);
  const name = (who: Who) => team(d[who].team)?.common_name ?? d[who].team;
  const changed = writeLineups(d, lineups).size > 0;
  const now = homeWin(d, lineups);
  const before = homeWin(d, savedLineups(d));
  const pct = chances(now);
  const why = causes(d, lineups);
  const over = isFinal(d) && d.home_score !== null && d.away_score !== null;
  const built = new Date(d.built_at).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

  return (
    <>
      <header className="page-head">
        {eyebrow}
        <h1>{name("away")} at {name("home")}</h1>
        <p className="muted">
          {dayLabel(d.game_date)}
          {over && `. Final score ${d.away_score}–${d.home_score}${d.last_period_type && d.last_period_type !== "REG" ? ` (${d.last_period_type})` : ""}; the forecast below was made before the game`}.
        </p>
      </header>

      <section className="card gm-chance">
        <h2 ref={heading} tabIndex={-1} className="cs-label">{changed ? "Chance to win with your changes" : "Chance to win"}</h2>
        <div className="gm-duel" aria-live="polite" aria-atomic="true">
          {(["away", "home"] as const).map((who) => {
            const moved = who === "home" ? now - before : before - now;
            return (
              <div key={who} className={`gm-side gm-${who}`}>
                <TeamLogo abbrev={d[who].team} url={team(d[who].team)?.logo_url ?? null} className="gm-biglogo" onDark />
                <div>
                  <Link to={`/teams/${d[who].team}`}>{name(who)}</Link>
                  <strong>{pct[who]}%</strong>
                  {changed && <span className={`gm-moved ${moved < 0 ? "gm-down" : "gm-up"}`}>{points(moved)} points</span>}
                </div>
              </div>
            );
          })}
        </div>
        <ChanceBar home={now} homeTeam={d.home.team} awayTeam={d.away.team} />
        <div className="gm-foot">
          <p className="muted small">
            Uses each team's last lineup and its likely goalie, because the real ones are announced shortly before the game. Made {built}.
          </p>
          {changed && (
            <div className="sim-actions">
              <button type="button" className="btn-link" onClick={() => navigator.clipboard?.writeText(window.location.href).then(() => setCopied(true), () => {})}>{copied ? "Link copied" : "Copy link"}</button>
              <button type="button" className="btn-link" onClick={() => { heading.current?.focus(); setParams({}, { replace: true, preventScrollReset: true }); }}>Undo all</button>
            </div>
          )}
        </div>
      </section>

      <section className="card">
        <div className="card-head">
          <h2>What decides it</h2>
          <p className="muted small">Points of win chance, and the team they help</p>
        </div>
        <dl className="gm-causes">
          {CAUSES.map(([k, label, note]) => {
            const v = why[k];
            const helps = Math.abs(v) < 0.0005 ? null : v > 0 ? "home" : "away";
            return (
              <div key={k}>
                <dt>{label}<span className="sim-meta">{note}</span></dt>
                <dd>{helps ? <><strong>{points(Math.abs(v))}</strong> {name(helps)}</> : <span className="muted">Even</span>}</dd>
              </div>
            );
          })}
        </dl>
      </section>

      <p className="gm-hint">
        The number by each player is how many points of win chance he adds for his team. Use <strong>Swap</strong> to change who plays; the list shows how far each change would move the chance.
      </p>
      <div className="gm-teams">
        {[...WHO].reverse().map((who) => <TeamLineup key={who} d={d} who={who} name={name(who)} lineups={lineups} onLineup={(change) => save(who, change)} />)}
      </div>

      <section className="card prose notes">
        <h2>How to read this</h2>
        <p>
          <strong>A skater's number</strong> compares him with a replacement-level player, the kind any team can call up, in the same minutes. It comes from
          his goals above replacement in the three seasons before this one, the same measure that is behind our <Link to="/methodology">contract values</Link>, and
          the ice time he usually gets. This season's play counts in the team's form, not here. A player with no earlier NHL seasons counts as replacement level, so his number is 0.0.
        </p>
        <p>
          <strong>A goalie's number</strong> compares him with an average goalie, by how many goals he has saved compared with what the shots against
          him were expected to bring. Recent games count more.
        </p>
        <p>
          <strong>Swaps</strong> share the team's ice time again among the players who are in. The model does not know who plays with whom, who has the
          power play, or who is hurt, so a player offered in the swap list may not be available.
        </p>
        <p>
          <strong>Paid</strong> is this season's cap hit and <strong>worth</strong> is what our model thinks the contract should cost. A small number next to a
          big cap hit is not a mistake in itself: one player changes a single game only a little.
        </p>
        <p>
          <strong>Does the lineup help?</strong> A little. Over eight seasons the forecasts beat team results alone in seven when the real lineup was
          known, but in only five with the last game's lineup and a guessed goalie, as here. The guess had both goalies right in about four games out of ten. The favourite won 59.6% of the 9,722 games we tested. Expected goals: <a href="https://moneypuck.com" target="_blank" rel="noreferrer">MoneyPuck.com</a>.
        </p>
      </section>
    </>
  );
}
