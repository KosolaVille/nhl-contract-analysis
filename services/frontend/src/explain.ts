// The contract value in plain words (Ville 2026-12-22): 2-4 sentences built by rules from the
// numbers the player page already shows, so they cannot disagree with it. No jargon: the
// words GAR, replacement and xG stay out. Pure function, unit-tested in explain.test.ts.

import type { BreakEvenYear, Category, PlayerValue } from "./api";
import { money, season } from "./format";

export type ViewId = "contract" | "projection" | "season" | "to_date";

/** Goals a season under which a factor is not worth a mention. */
const MIN_FACTOR = 0.5;
/** A gap to the cap hit under this reads as "about the same". */
const CLOSE = 500_000;

export const FACTOR_WORDS: Record<string, string> = {
  ev_offense: "the team's attack with him on the ice",
  ev_defense: "the team's defending with him on the ice",
  finishing: "finishing",
  powerplay: "power-play work",
  penalty_kill: "penalty killing",
  penalties: "the balance of penalties drawn and taken",
  puck: "winning and keeping the puck",
  hd_defense: "defending close to the net",
  blocks: "shot blocking",
  usage: "tough minutes",
  role: "the minutes his coach trusts him with",
  shooting: "creating his own shots",
  playmaking: "passing",
  aging: "his age",
  low_danger: "his work on easy shots",
  medium_danger: "his work on medium-difficulty shots",
  high_danger: "his work on the hardest shots",
};

/** Every league minimum salary on the site is under this. */
const NEAR_MINIMUM = 1_000_000;

/** "$9.5M" / "$850K": rounded, since the sentences say "about". */
function about(n: number): string {
  const a = Math.abs(n);
  return Math.round(a / 1_000) >= 1_000 ? `$${(a / 1_000_000).toFixed(1).replace(/\.0$/, "")}M` : `$${Math.round(a / 1_000)}K`;
}

const list = (xs: string[]) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);
const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

interface Numbers {
  view: ViewId;
  category: Category;
  /** His level in goals, the page's GAR. */
  goals: number;
  value: number;
  low: number;
  high: number;
  capHit: number;
  surplus: number;
  seasons: number;
  factors: [string, number][];
}

/** The numbers of the picked view; the projection when the view has none, as on the page. */
function numbers(v: PlayerValue, wanted: ViewId): Numbers | null {
  const w = wanted === "projection" ? undefined : v.views[wanted];
  const src = w ?? v;
  if (src.category === null || src.value === null || src.cap_hit === null || src.surplus === null) return null;
  return {
    view: w ? wanted : "projection",
    category: src.category,
    goals: Number(w ? w.gar : v.projected_gar),
    value: Number(src.value),
    low: Number(src.value_low),
    high: Number(src.value_high),
    capHit: Number(src.cap_hit),
    surplus: Number(src.surplus),
    seasons: w ? Number(w.seasons) : 1,
    factors: src.factors,
  };
}

const GRADE: Record<Category, string> = {
  Bargain: "a great contract for the team",
  "Good value": "a good contract for the team",
  Fair: "a fair contract",
  Overpay: "a bad contract for the team",
  "Dead money": "a very bad contract for the team",
};

function verdict(n: Numbers, seasonName: string): string {
  const close = n.category === "Fair" && Math.abs(n.surplus) < CLOSE;
  const leaning = n.category === "Fair" && !close ? `, leaning ${n.surplus > 0 ? "good" : "expensive"}` : "";
  const grade = GRADE[n.category] + leaning;
  const years = Math.round(n.seasons * 10) / 10;
  const past = n.view === "to_date";
  const opening = {
    contract: `This is ${grade}.`,
    projection: `For ${seasonName}, this is ${grade}.`,
    season: `On this season's play alone, this is ${grade}.`,
    to_date: `So far this has been ${grade}.`,
  }[n.view];
  const span = {
    contract: years === 1 ? "Over the one season counted" : `Over the ${years} seasons counted`, // missed seasons are not
    projection: "Over the full season",
    season: "At this pace",
    to_date: years === 1 ? "In the one season played" : `In the ${years} seasons played`,
  }[n.view];
  const is = past ? "was" : "is";
  if (n.category === "Dead money" && n.value < NEAR_MINIMUM) {
    return `${opening} ${span}, his play ${is} at about the level of a minimum-salary player, against a ${money(n.capHit)} cap hit.`;
  }
  const perSeason = (n.view === "contract" || past) && years !== 1 ? " a season" : "";
  const gap = close
    ? `close to his ${money(n.capHit)} cap hit`
    : `${about(n.surplus)} ${n.surplus >= 0 ? "more" : "less"} than his ${money(n.capHit)} cap hit`;
  return `${opening} ${span}, his play ${is} worth about ${about(n.value)}${perSeason}, ${gap}.`;
}

function drivers(n: Numbers, goalie: boolean, seasonName: string): string | null {
  // "Contract so far" adds its seasons up; the threshold is per season.
  const min = MIN_FACTOR * (n.view === "to_date" ? Math.max(n.seasons, 1) : 1);
  const named = n.factors.filter(([k, g]) => FACTOR_WORDS[k] && Math.abs(g) >= min);
  const words = (sign: 1 | -1) =>
    named
      .filter(([, g]) => g * sign > 0)
      .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
      .slice(0, 2)
      .map(([k]) => FACTOR_WORDS[k]);
  const [up, down] = [words(1), words(-1)];
  // The base every regular earns by playing more than a call-up would.
  const base = n.factors.find(([k]) => k === "replacement")?.[1] ?? 0;
  const lifts = base >= min ? [goalie ? "a regular workload" : "regular ice time", ...up] : up;
  const pull = down.length > 1 ? "pull" : "pulls";
  if (!lifts.length && !down.length) return null;
  // A defenceman under replacement in goals can still be worth his minutes.
  const minutes = n.factors.find(([k]) => k === "role")?.[1] ?? 0;
  if (n.goals + minutes / (n.view === "to_date" ? n.seasons : 1) <= 0 || n.category === "Dead money") {
    // Nothing to explain where value comes from: start from what holds him back.
    if (!down.length) return `${capital(list(lifts))} ${lifts.length > 1 ? "help" : "helps"}, but not enough.`;
    return `${capital(list(down))} ${pull} him down most${lifts.length ? `; ${list(lifts)} ${lifts.length > 1 ? "help" : "helps"}, but not enough` : ""}.`;
  }
  if (!lifts.length) return `${capital(list(down))} ${pull} his value down.`;
  // The whole-contract view shows this season's factors, so the sentence says so.
  const what = n.view === "contract" ? `The ${seasonName} forecast` : "His value";
  return `${what} comes mainly from ${list(lifts)}${down.length ? `, while ${list(down)} ${pull} it down` : ""}.`;
}

function certainty(n: Numbers): string {
  if (n.view === "to_date") return "The value looks only at games already played, not at a forecast.";
  const range = `the likely (90%) range, ${about(n.low)} to ${about(n.high)},`;
  const basis = { season: "The value rests on part of one season", contract: "The value includes a forecast", projection: "The value is a forecast" }[n.view];
  if (about(n.low) === about(n.high)) return `${basis}, and its whole likely (90%) range stays at about ${about(n.low)}.`;
  // The rating compares him with his position, so a clear gap can still be rated fair.
  if (n.category === "Fair" && n.low > n.capHit) return `${basis}: ${range} is all above his cap hit, but the gap is too small to rate higher than fair.`;
  if (n.category === "Fair" && n.high < n.capHit) return `${basis}: ${range} is all below his cap hit, but the gap is not among the widest at his position, so it is rated fair.`;
  if (n.low > n.capHit) return `${basis}, but a fairly clear one: even the low end of ${range} is above his cap hit.`;
  if (n.high < n.capHit) return `${basis}, but a fairly clear one: even the high end of ${range} is below his cap hit.`;
  return `${basis} and it is uncertain: ${range} includes his cap hit.`;
}

const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;

/** The contract views judge played seasons too; what it takes concerns only those left. */
const looking = (n: Numbers, left: number): string =>
  n.view !== "contract" && n.view !== "to_date" ? ""
  : left > 1 ? `Looking only at the ${left} seasons left, this one included, `
  : "Looking only at this season, ";

/** Points at this season's pace, on the line between the table's two levels of the season. */
function pacePoints(y: BreakEvenYear, goals: number): number | null {
  const [need, expected] = [Number(y.breakeven_gar), Number(y.expected_gar)];
  if (Math.abs(need - expected) < 0.5) return null;
  const perGoal = (y.required.points - y.expected.points) / (need - expected);
  return Math.max(0, y.expected.points + perGoal * (goals - expected));
}

/** Skaters: the break-even table, as the point totals that typically come with that level. */
function skaterTarget(n: Numbers, years: BreakEvenYear[], defence: boolean): string | null {
  const now = n.view === "projection" || n.view === "season";
  const used = (now ? years.slice(0, 1) : years).filter((y) => y.required.points !== undefined && y.expected.points !== undefined);
  // No value is under the minimum salary, so a minimum deal has no level to reach.
  if (!used.length || (n.value < NEAR_MINIMUM && n.surplus >= 0)) return null;
  const needed = mean(used.map((y) => y.required.points));
  const pace = n.view === "season";
  const level = pace ? pacePoints(used[0], n.goals) : mean(used.map((y) => y.expected.points));
  const [need, has] = [Math.round(needed), level === null ? null : Math.round(level)];
  const target = `${looking(n, used.length)}${now ? "To be worth his cap hit this season" : "to be worth his cap hit"}, he needs the overall impact of a typical ${need}-point player${defence ? " in the minutes he plays" : ""}`;
  if (need <= 0) return null; // his minutes alone are worth the cap hit
  if (has === null) return `${target}.`;
  const who = pace ? "his current pace" : "the forecast";
  if (need === has) return `${target}, which is right where ${who} has him.`;
  return `${target}; ${who} has him ${has > need ? "above" : "below"} that, at the level of ${has} points.`;
}

/** Goals this season between his level and his cap hit's, from the slope of the value range. */
function goalieGoals(v: PlayerValue, n: Numbers): number | null {
  // Played seasons cannot change, so the contract views count from this season's forecast.
  const src = (n.view === "season" && v.views.season) || v;
  const goals = n.view === "season" ? n.goals : Number(v.projected_gar);
  const [value, low, high] = [Number(src.value), Number(src.value_low), Number(src.value_high)];
  const [goalsLow, goalsHigh] = [Number(src.gar_low), Number(src.gar_high)];
  // The value stays at the minimum salary until his level is above zero, so the slope and
  // the count start from there.
  const from = Math.max(goals, 0);
  // The range is cut at the minimum and the maximum salary; the steeper side is the uncut one.
  const slope = Math.max((high - value) / (goalsHigh - from), goals > 0 ? (value - low) / (goals - goalsLow) : 0);
  if (goalsHigh <= from || !Number.isFinite(slope) || slope <= 0) return null;
  return Math.round((value - Number(src.cap_hit)) / slope + goals - from);
}

function goalieTarget(v: PlayerValue, n: Numbers): string | null {
  const goals = goalieGoals(v, n);
  if (goals === null) return null;
  const start = looking(n, 1);
  const to = start ? "to" : "To";
  const than = n.view === "season" ? "at his current pace" : "the forecast expects";
  const count = (word: string) => `${Math.abs(goals)} ${word} ${Math.abs(goals) === 1 ? "goal" : "goals"}`;
  if (goals === 0) return `${start}${to} be worth his cap hit, he needs to keep playing ${n.view === "season" ? "at this pace" : "as the forecast expects"}.`;
  return goals < 0
    ? `${start}${to} be worth his cap hit, he needs to save about ${count("more")} than ${than}.`
    : `${start}${start ? "he" : "He"} could save about ${count("fewer")} than ${than} and still be worth his cap hit.`;
}

/** 2-4 sentences on the picked view: good or bad, why, how sure, and what it takes. */
export function explainValue(v: PlayerValue, view: ViewId = "contract"): string[] {
  if (v.status !== "valued") return [];
  const n = numbers(v, view);
  if (!n) return [];
  const goalie = v.position_group === "G";
  const seasonName = v.season_id ? season(v.season_id) : "this season";
  return [
    verdict(n, seasonName),
    drivers(n, goalie, seasonName),
    certainty(n),
    goalie ? goalieTarget(v, n) : skaterTarget(n, v.breakeven, v.position_group === "D"),
  ].filter((s): s is string => s !== null);
}
