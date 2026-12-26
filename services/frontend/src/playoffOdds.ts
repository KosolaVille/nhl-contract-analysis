// Plays the rest of the season many times, with and without a trade. Same steps as
// services/model/src/nhl_model/playoffs.py; both are tested on the same saved season.
import type { OutlookGoalie, OutlookSkater, OutlookTeam, SeasonOutlook } from "./api";

const TEAM_HOURS = 5; // five skaters for sixty minutes
// Who fills an empty place: a call-up at replacement level with fourth-line minutes.
const FILL: Omit<OutlookSkater, "position"> = { player_id: 0, seconds: 660, gar60: 0, plays: true };
export const RUNS = 5000;
const NO_GOALIE_RATE = -0.03; // as in playoffs.py
const SEED = 20262027;

/** Goals above replacement per game, and each skater's hours. */
export function lineupValue(men: OutlookSkater[]): { value: number; hours: Map<number, number> } {
  const seconds = men.reduce((s, p) => s + p.seconds, 0);
  const hours = new Map(men.map((p) => [p.player_id, (p.seconds / seconds) * TEAM_HOURS]));
  return { value: men.reduce((s, p) => s + (p.seconds / seconds) * TEAM_HOURS * p.gar60, 0), hours };
}

/** The lineup after a trade. The new men play if they usually get more ice time than the last man
 * in; an empty place goes to a call-up. */
export function lineupAfter(team: OutlookTeam, out: Set<number>, into: OutlookSkater[]): OutlookSkater[] {
  const now = team.skaters.filter((p) => p.plays);
  return (["F", "D"] as const).flatMap((position) => {
    const places = now.filter((p) => p.position === position).length;
    const men = [...now.filter((p) => !out.has(p.player_id)), ...into].filter((p) => p.position === position);
    men.sort((a, b) => b.seconds - a.seconds || a.player_id - b.player_id);
    const chosen = men.slice(0, places);
    while (chosen.length < places) chosen.push({ ...FILL, position });
    return chosen;
  });
}

/** Share of the games left by goalie: as they shared the last ten, two goalies at most. */
export function goalieShares(goalies: OutlookGoalie[]): Map<number, number> {
  const two = [...goalies].sort((a, b) => b.starts - a.starts || b.rate - a.rate).slice(0, 2);
  const starts = two.reduce((s, g) => s + g.starts, 0);
  return new Map(two.map((g) => [g.player_id, starts ? g.starts / starts : 1 / two.length]));
}

export interface Shift {
  mid: number; // change in the team's strength, log-odds
  sd: number; // how far off that can be
}

/** What a trade does to one team. `out` and `into`: player ids. */
export function shift(team: OutlookTeam, out: number[], arriving: number[], data: SeasonOutlook): Shift {
  // The outlook is from this morning: after a real trade he may be on the new team already.
  const here = new Set([...team.skaters, ...team.goalies].map((p) => p.player_id));
  const into = arriving.filter((id) => !here.has(id));
  const men = new Map(data.teams.flatMap((t) => t.skaters).map((p) => [p.player_id, p]));
  const keepers = new Map(data.teams.flatMap((t) => t.goalies).map((g) => [g.player_id, g]));
  const gone = new Set(out);
  const before = lineupValue(team.skaters.filter((p) => p.plays));
  const after = lineupValue(lineupAfter(team, gone, into.flatMap((id) => men.get(id) ?? [])));
  const skaters = data.coef.lineup * (after.value - before.value);

  const own = team.goalies;
  const next = [...own.filter((g) => !gone.has(g.player_id)), ...into.flatMap((id) => keepers.get(id) ?? [])];
  const moved = [...out, ...into].some((id) => keepers.has(id));
  const [was, will] = [goalieShares(own), goalieShares(moved ? next : own)];
  const rate = (shares: Map<number, number>) => (shares.size ? [...shares].reduce((s, [id, x]) => s + x * keepers.get(id)!.rate, 0) : NO_GOALIE_RATE);
  const goalies = moved ? data.coef.goalie * (rate(will) - rate(was)) : 0;

  // How wrong this can be: the weight of lineups and goalies as a whole, and each moved player's own estimate.
  let variance = (data.error.effect * skaters) ** 2 + (data.error.goalie_effect * goalies) ** 2;
  for (const id of new Set([...out, ...into])) {
    if (men.has(id)) variance += (data.coef.lineup * data.error.skater * ((after.hours.get(id) ?? 0) - (before.hours.get(id) ?? 0))) ** 2;
    if (keepers.has(id)) variance += (data.coef.goalie * data.error.goalie * ((will.get(id) ?? 0) - (was.get(id) ?? 0))) ** 2;
  }
  return { mid: skaters + goalies, sd: Math.sqrt(variance) };
}

/** Small, fast and repeatable random numbers in [0, 1): mulberry32. */
function random(seed: number): () => number {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

type Table = { points: Int32Array; wins: Int32Array; row: Int32Array };

/** Each team's chance to make the playoffs, for every scenario: a list of changes in strength by place
 * in data.teams. The luck is the same in all of them, so they differ only by the changes. Pauses
 * now and then, so a page can stay responsive. */
export function* playSeasons(data: SeasonOutlook, scenarios: number[][], runs = RUNS): Generator<undefined, number[][]> {
  const { teams, games, spread } = data;
  const n = teams.length;
  const { past_regulation: ot, overtime_slope: slope, shootout: so } = data.chances;
  const next = random(SEED);
  const made = scenarios.map(() => new Array<number>(n).fill(0));
  const strength = new Float64Array(n);
  const luck = new Float64Array(games.length);
  const tie = new Float64Array(n);
  const key = new Float64Array(n);
  const table = (): Table => ({ points: new Int32Array(n), wins: new Int32Array(n), row: new Int32Array(n) });
  const [shared, own] = [table(), table()];
  // Most games are the same in every scenario and are played once.
  const moves = (i: number) => scenarios.some((s) => (s[i] ?? 0) !== 0);
  const touched = games.flatMap(([h, a], g) => (moves(h) || moves(a) ? [g] : []));
  const same = games.flatMap(([h, a], g) => (moves(h) || moves(a) ? [] : [g]));
  const conferences = [...new Set(teams.map((t) => t.conference))].map((c) => teams.flatMap((t, i) => (t.conference === c ? [i] : [])));
  const names = [...new Set(teams.map((t) => t.division))];
  const division = teams.map((t) => names.indexOf(t.division));
  const taken = new Int32Array(names.length);

  const play = (g: number, change: number[] | null, to: Table) => {
    const [h, a, edge] = games[g];
    const p = 1 / (1 + Math.exp(-(edge + strength[h] - strength[a] + (change ? (change[h] ?? 0) - (change[a] ?? 0) : 0))));
    const u = luck[g];
    const homeOt = ot * (0.5 + slope * (p - 0.5));
    const reg = Math.min(Math.max(p - homeOt, 0), 1 - ot);
    const home = u < reg + homeOt;
    const w = home ? h : a;
    to.points[w] += 2;
    if (u < reg || u >= reg + ot) {
      to.wins[w]++;
      to.row[w]++;
    } else {
      to.points[home ? a : h]++;
      const shootout = u >= reg + homeOt * (1 - so) && u < reg + homeOt + (ot - homeOt) * so;
      if (!shootout) to.row[w]++;
    }
  };

  for (let run = 0; run < runs; run++) {
    if (run % 250 === 249) yield;
    for (let i = 0; i < n; i++) {
      strength[i] = teams[i].strength + spread * Math.sqrt(-2 * Math.log(1 - next())) * Math.cos(2 * Math.PI * next());
      tie[i] = next();
      shared.points[i] = teams[i].points;
      shared.wins[i] = teams[i].reg_wins;
      shared.row[i] = teams[i].row;
    }
    for (let g = 0; g < games.length; g++) luck[g] = next();
    for (const g of same) play(g, null, shared);
    scenarios.forEach((change, k) => {
      own.points.set(shared.points);
      own.wins.set(shared.wins);
      own.row.set(shared.row);
      for (const g of touched) play(g, change, own);
      for (let i = 0; i < n; i++) key[i] = own.points[i] * 1e4 + own.wins[i] * 1e2 + own.row[i] + tie[i];
      taken.fill(0);
      // The top three of each division, and the two best of the rest in each conference.
      for (const inside of conferences) {
        inside.sort((x, y) => key[y] - key[x]);
        let wild = 0;
        for (const i of inside) {
          if (taken[division[i]] < 3) taken[division[i]]++;
          else if (wild < 2) wild++;
          else continue;
          made[k][i]++;
        }
      }
    });
  }
  return made.map((m) => m.map((x) => x / runs));
}

/** Runs a paused calculation to its end. */
export function finish<T>(steps: Generator<undefined, T>): T {
  for (;;) {
    const { done, value } = steps.next();
    if (done) return value as T;
  }
}

export const playoffChances = (data: SeasonOutlook, change: number[] = [], runs = RUNS): number[] => finish(playSeasons(data, [change], runs))[0];

export interface PlayoffEffect {
  before: number;
  after: number;
  low: number; // the change is between low and high four times in five
  high: number;
}

const RANGE = 1.28; // 80% of a normal distribution

/** Both teams' chances with and without the trade; null when a team is not in the data. */
export function* tradeEffect(data: SeasonOutlook, teams: [string, string], sends: [number[], number[]], runs = RUNS): Generator<undefined, [PlayoffEffect, PlayoffEffect] | null> {
  const at = teams.map((t) => data.teams.findIndex((x) => x.team === t));
  if (at.includes(-1)) return null;
  const moves = at.map((i, k) => shift(data.teams[i], sends[k], sends[1 - k], data));
  const scenario = (za: number, zb: number) => {
    const change = data.teams.map(() => 0);
    at.forEach((i, k) => (change[i] = moves[k].mid + [za, zb][k] * moves[k].sd));
    return change;
  };
  const still = moves.every((m) => m.mid === 0 && m.sd === 0);
  const [now, ...after] = yield* playSeasons(data, still ? [[]] : [[], scenario(0, 0), scenario(-RANGE, 0), scenario(RANGE, 0), scenario(0, -RANGE), scenario(0, RANGE)], runs);
  return at.map((i, k) => {
    const before = now[i];
    if (still) return { before, after: before, low: 0, high: 0 };
    return { before, after: after[0][i], low: after[1 + 2 * k][i] - before, high: after[2 + 2 * k][i] - before };
  }) as [PlayoffEffect, PlayoffEffect];
}

/** Skaters sent away who were not in their team's last lineup: losing them costs nothing here. */
export function notPlaying(data: SeasonOutlook, ids: number[]): number[] {
  const out = new Set(data.teams.flatMap((t) => t.skaters.filter((p) => !p.plays).map((p) => p.player_id)));
  return ids.filter((id) => out.has(id));
}

/** Players the season data does not know, such as one in the minors: they do not move the chances. */
export function notCounted(data: SeasonOutlook, ids: number[]): number[] {
  const known = new Set(data.teams.flatMap((t) => [...t.skaters, ...t.goalies].map((p) => p.player_id)));
  return ids.filter((id) => !known.has(id));
}

/** "43%"; the ends are never quite certain. */
export function percent(p: number): string {
  if (p < 0.005) return "under 1%";
  if (p > 0.995) return "over 99%";
  return `${Math.round(p * 100)}%`;
}

const signed = (d: number) => {
  const n = Math.round(d * 100);
  return n > 0 ? `+${n}` : n < 0 ? `−${-n}` : "0";
};

/** What the change amounts to in words. */
export function effectText(e: PlayoffEffect): string {
  if (e.low === 0 && e.high === 0) return "No change";
  const [low, high] = [signed(e.low), signed(e.high)];
  const change = e.after - e.before;
  // "6% → 7%" next to "+2 points" looks like a mistake, so the change is the one between the
  // percents shown. At the ends no exact percent is shown, and the true change is given.
  const exact = [e.before, e.after].every((p) => p >= 0.005 && p <= 0.995);
  const points = exact ? Math.round(e.after * 100) - Math.round(e.before * 100) : Math.round(change * 100);
  const size = Math.abs(change) < 0.005 || points === 0 ? "Less than 1 percentage point" : `${signed(points / 100)} ${Math.abs(points) === 1 ? "percentage point" : "percentage points"}`;
  return low === high ? size : `${size}, likely between ${low} and ${high}`;
}
