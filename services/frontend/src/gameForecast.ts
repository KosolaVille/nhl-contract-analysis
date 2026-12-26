// The game model's sum, redone in the browser when a visitor changes a lineup.
// Same formula as services/model/src/nhl_model/game_model.py; a Python test checks that the
// saved numbers add up to the saved probability.
import type { ForecastSide, ForecastSkater, GameForecast, GameForecastDetail } from "./api";

export type Who = "home" | "away";
export const WHO = ["home", "away"] as const;

/** Who is in: skaters on the ice and the goalie, per team. */
export interface Lineup {
  skaters: number[];
  goalie: number | null;
}
export type Lineups = Record<Who, Lineup>;

const TEAM_HOURS = 5; // five skaters for sixty minutes

export function savedLineup(side: ForecastSide): Lineup {
  return { skaters: side.skaters.filter((p) => p.plays).map((p) => p.player_id), goalie: side.starter };
}
export const savedLineups = (d: GameForecastDetail): Lineups => ({ home: savedLineup(d.home), away: savedLineup(d.away) });

/** Goals above replacement per game. `flat` counts that player as replacement level. */
function lineupValue(side: ForecastSide, lineup: Lineup, flat?: number): number {
  const on = new Set(lineup.skaters);
  let seconds = 0;
  let sum = 0;
  for (const p of side.skaters) {
    if (!on.has(p.player_id)) continue;
    seconds += p.seconds;
    if (p.player_id !== flat) sum += p.seconds * p.gar60;
  }
  return seconds ? (sum / seconds) * TEAM_HOURS : 0;
}

const goalieRate = (side: ForecastSide, id: number | null) => side.goalies.find((g) => g.player_id === id)?.rate ?? 0;

export interface Parts {
  ice: number;
  form: number;
  rest: number;
  skaters: number;
  goalies: number;
}

/** Log-odds of a home win by cause. */
export function parts(d: GameForecastDetail, lineups: Lineups, flat?: { who: Who; id: number }): Parts {
  const { lineup, lineup_change, goalie } = d.coef;
  let skaters = 0;
  let goalies = 0;
  for (const who of WHO) {
    const sign = who === "home" ? 1 : -1;
    const here = flat?.who === who ? flat.id : undefined;
    const v = lineupValue(d[who], lineups[who], here);
    skaters += sign * (lineup * v + lineup_change * (v - d[who].base));
    if (here === undefined || here !== lineups[who].goalie) goalies += sign * goalie * goalieRate(d[who], lineups[who].goalie);
  }
  return { ice: d.ice, form: d.form, rest: d.rest, skaters, goalies };
}

const chance = (p: Parts) => 1 / (1 + Math.exp(-(p.ice + p.form + p.rest + p.skaters + p.goalies)));

/** Home team's chance to win with these lineups. */
export const homeWin = (d: GameForecastDetail, lineups: Lineups): number => chance(parts(d, lineups));

/** How much the home team's chance would drop without each cause. The causes overlap a little, so they need not add up. */
export function causes(d: GameForecastDetail, lineups: Lineups): Record<keyof Parts, number> {
  const p = parts(d, lineups);
  const now = chance(p);
  const without = (k: keyof Parts) => now - chance({ ...p, [k]: 0 });
  return { ice: without("ice"), form: without("form"), rest: without("rest"), skaters: without("skaters"), goalies: without("goalies") };
}

/** What one player adds to his own team's chance, against a replacement-level skater with the same minutes
 * or an average goalie. */
export function effect(d: GameForecastDetail, lineups: Lineups, who: Who, id: number): number {
  const diff = homeWin(d, lineups) - chance(parts(d, lineups, { who, id }));
  return who === "home" ? diff : -diff;
}

/** Players a skater can be swapped with: same job, not in the lineup, the ones who usually play the most first. */
export function bench(side: ForecastSide, lineup: Lineup, group: ForecastSkater["group"]): ForecastSkater[] {
  return side.skaters.filter((p) => p.group === group && !lineup.skaters.includes(p.player_id)).sort((a, b) => b.seconds - a.seconds);
}

export function swap(lineup: Lineup, out: number, into: number): Lineup {
  return { ...lineup, skaters: lineup.skaters.map((p) => (p === out ? into : p)) };
}

/** Cap hits on the ice, and how many of the players have no contract in our data. */
export function payroll(side: ForecastSide, lineup: Lineup): { total: number; unknown: number } {
  const on = new Set([...lineup.skaters, lineup.goalie]);
  let total = 0;
  let unknown = 0;
  for (const p of [...side.skaters, ...side.goalies]) {
    if (!on.has(p.player_id)) continue;
    if (p.cap_hit === null) unknown += 1;
    else total += Number(p.cap_hit);
  }
  return { total, unknown };
}

// ---------------------------------------------------------------- in the address
const KEY: Record<Who, [string, string]> = { home: ["home", "homegoalie"], away: ["away", "awaygoalie"] };

/** `?home=out.in,out.in&awaygoalie=id`; anything unknown or impossible is dropped. */
export function readLineups(params: URLSearchParams, d: GameForecastDetail): Lineups {
  const out = savedLineups(d);
  for (const who of WHO) {
    const [skaters, goalie] = KEY[who];
    const group = new Map(d[who].skaters.map((p) => [p.player_id, p.group]));
    for (const pair of (params.get(skaters) ?? "").split(",")) {
      const [o, i] = pair.split(".").map(Number);
      const on = out[who].skaters;
      if (on.includes(o) && group.has(i) && !on.includes(i) && group.get(o) === group.get(i)) out[who] = swap(out[who], o, i);
    }
    const g = Number(params.get(goalie));
    if (d[who].goalies.some((x) => x.player_id === g)) out[who] = { ...out[who], goalie: g };
  }
  return out;
}

export function writeLineups(d: GameForecastDetail, now: Lineups): URLSearchParams {
  const params = new URLSearchParams();
  for (const who of WHO) {
    const [skaters, goalie] = KEY[who];
    const saved = savedLineup(d[who]);
    const group = new Map(d[who].skaters.map((p) => [p.player_id, p.group]));
    const added = now[who].skaters.filter((p) => !saved.skaters.includes(p));
    const pairs = saved.skaters
      .filter((p) => !now[who].skaters.includes(p))
      .map((o) => `${o}.${added.splice(added.findIndex((p) => group.get(p) === group.get(o)), 1)[0]}`);
    if (pairs.length) params.set(skaters, pairs.join(","));
    if (now[who].goalie !== saved.goalie && now[who].goalie !== null) params.set(goalie, String(now[who].goalie));
  }
  return params;
}

// ---------------------------------------------------------------- display
export const isFinal = (g: { game_state: string | null }) => g.game_state === "OFF" || g.game_state === "FINAL";
/** Started, but we have not fetched the result yet: that happens once a day. */
export const isStarted = (g: { game_state: string | null; start_time_utc: string | null }, now = Date.now()) =>
  !isFinal(g) && (g.game_state === "LIVE" || g.game_state === "CRIT" || (g.start_time_utc !== null && Date.parse(g.start_time_utc) < now));

/** Whole percents that add up to 100. */
export function chances(home: number): Record<Who, number> {
  const h = Math.round(home * 100);
  return { home: h, away: 100 - h };
}

/** "+1.2" / "−0.4" percentage points. */
export function points(v: number): string {
  const n = Math.round(v * 1000) / 10;
  if (n === 0) return "0.0";
  return `${n > 0 ? "+" : "−"}${Math.abs(n).toFixed(1)}`;
}

export function dayLabel(iso: string): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
}

function byDay<T extends { game_date: string }>(games: T[]): [string, T[]][] {
  const out = new Map<string, T[]>();
  for (const g of games) out.set(g.game_date, [...(out.get(g.game_date) ?? []), g]);
  return [...out];
}

/** The days to choose from: those with a game still to finish, then the finished ones, latest first.
    `day` is the one shown: the asked one when it has games, else the first to come, else the latest results.
    A game left unfinished for over a day (postponed, or its result is late) does not hold the page on an old day. */
export function pickDay(games: GameForecast[], asked: string | null, now = Date.now()) {
  const days = byDay(games);
  const coming = days.filter(([, of]) => !of.every(isFinal));
  const results = days.filter(([, of]) => of.every(isFinal)).reverse();
  const all = [...coming, ...results];
  const isCurrent = (g: GameForecast) => !isFinal(g) && Date.parse(g.start_time_utc ?? `${g.game_date}T23:59:59Z`) > now - 24 * 3600_000;
  const day = all.find(([d]) => d === asked) ?? coming.find(([, of]) => of.some(isCurrent)) ?? results[0] ?? all[0];
  return { coming: coming.map(([d]) => d), results: results.map(([d]) => d), day: day?.[0] ?? null, games: day?.[1] ?? [] };
}
