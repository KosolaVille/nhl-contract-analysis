import type { Contract } from "./api";

/** NHL seasons turn over on 1 July: 2026-12-22 -> 20262027. */
export function seasonOn(day: Date): number {
  const y = day.getMonth() >= 6 ? day.getFullYear() : day.getFullYear() - 1;
  return y * 10000 + y + 1;
}

export function lastSeason(c: Pick<Contract, "start_season" | "length_years">): number {
  return c.start_season + (c.length_years - 1) * 10001;
}

/** The contract in force in a season, and one already signed for later (an extension). */
export function splitContracts(contracts: Contract[], seasonId: number): { current?: Contract; upcoming?: Contract } {
  const byStart = [...contracts].sort((a, b) => a.start_season - b.start_season);
  return {
    current: byStart.filter((c) => c.start_season <= seasonId && seasonId <= lastSeason(c)).pop(),
    upcoming: byStart.find((c) => c.start_season > seasonId),
  };
}
