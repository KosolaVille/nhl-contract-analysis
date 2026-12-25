// Numbers behind the "How accurate is the model?" page. Pure, unit-tested in accuracy.test.ts.
import type { RangeTest, TestedDeal } from "./api";

export const M = 1_000_000;
/** A prediction this close to the real deal counts as close. */
export const CLOSE = 1 * M;

/** What he signed for less what the model said, in dollars a year. Positive: he got more. */
export const miss = (d: TestedDeal): number => Number(d.paid) - Number(d.predicted);

export type Side = "more" | "close" | "less";
export function side(d: TestedDeal): Side {
  const m = miss(d);
  if (Math.abs(m) <= CLOSE) return "close";
  return m > 0 ? "more" : "less";
}

const mean = (xs: number[]): number => xs.reduce((a, b) => a + b, 0) / xs.length;

export interface Summary {
  n: number;
  /** Average size of the miss. */
  error: number;
  /** The same for the simple guess: the average of the ten most similar earlier deals. */
  simpleError: number;
  /** Share of the simple guess's error that the model removes; negative if it is worse. */
  better: number;
  closeShare: number;
  /** Average of signed less predicted: positive when the model says too little. */
  lean: number;
  knownTermError: number;
  termError: number;
}

export function summarize(deals: TestedDeal[]): Summary | null {
  if (deals.length === 0) return null;
  const error = mean(deals.map((d) => Math.abs(miss(d))));
  const simpleError = mean(deals.map((d) => Math.abs(Number(d.paid) - Number(d.simple_guess))));
  return {
    n: deals.length,
    error,
    simpleError,
    better: simpleError > 0 ? 1 - error / simpleError : 0,
    closeShare: deals.filter((d) => side(d) === "close").length / deals.length,
    lean: mean(deals.map(miss)),
    knownTermError: mean(deals.map((d) => Math.abs(Number(d.paid) - Number(d.predicted_known_term)))),
    termError: mean(deals.map((d) => Math.abs(d.term - d.predicted_term))),
  };
}

/** The deals the model missed by the most, on one side. */
export function biggestMisses(deals: TestedDeal[], which: "more" | "less", n: number): TestedDeal[] {
  const sign = which === "more" ? 1 : -1;
  return deals
    .filter((d) => side(d) === which)
    .sort((a, b) => sign * (miss(b) - miss(a)))
    .slice(0, n);
}

export interface GroupError {
  label: string;
  n: number;
  error: number;
  /** Average miss as a share of the average deal of the group. */
  share: number;
}

const SIZES: [string, number, number][] = [
  ["Under $2M", 0, 2 * M],
  ["$2M to $5M", 2 * M, 5 * M],
  ["$5M to $8M", 5 * M, 8 * M],
  ["$8M and up", 8 * M, Infinity],
];
const KINDS: [string, string, string][] = [
  ["Forwards, UFA", "F", "UFA"],
  ["Forwards, RFA", "F", "RFA"],
  ["Defensemen, UFA", "D", "UFA"],
  ["Defensemen, RFA", "D", "RFA"],
];

function group(label: string, deals: TestedDeal[]): GroupError[] {
  if (deals.length === 0) return [];
  const error = mean(deals.map((d) => Math.abs(miss(d))));
  return [{ label, n: deals.length, error, share: error / mean(deals.map((d) => Number(d.paid))) }];
}

/** By what the model said, because that is what a visitor sees before a player signs. */
export const errorBySize = (deals: TestedDeal[]): GroupError[] =>
  SIZES.flatMap(([label, lo, hi]) =>
    group(label, deals.filter((d) => Number(d.predicted) >= lo && Number(d.predicted) < hi)),
  );

export const errorByKind = (deals: TestedDeal[]): GroupError[] =>
  KINDS.flatMap(([label, pos, status]) =>
    group(label, deals.filter((d) => d.position_group === pos && d.fa_status === status)),
  );

/** About 70 and 56 games: totals fall short of a projection for 82. */
export const SHORT_SEASONS = [20192020, 20202021];

/** Share of all tested player seasons inside the 90% range. */
export function rangeHeld(ranges: RangeTest[]): { n: number; within: number; below: number; above: number } | null {
  const n = ranges.reduce((a, r) => a + r.n, 0);
  if (n === 0) return null;
  const within = ranges.reduce((a, r) => a + r.within90 * r.n, 0) / n;
  const below = ranges.reduce((a, r) => a + r.below90 * r.n, 0) / n;
  return { n, within, below, above: 1 - within - below };
}

/** "$1.05M": two decimals of a million, for averages. */
export const averageMoney = (v: number): string => `$${(Math.abs(v) / M).toFixed(2)}M`;
/** "$6.3M": one decimal, for a single deal. */
export const roundMoney = (v: number | string): string => `$${(Number(v) / M).toFixed(1)}M`;
