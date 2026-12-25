// How much each team gets for its cap. Pure functions, unit-tested in capValue.test.ts.
import type { CapValuePlayer } from "./api";

export interface CapFilter {
  position: string; // "", F, D or G
  /** Leave out entry-level deals, and players without a contract on file, who are mostly on one. */
  noEntryLevel: boolean;
}

export interface TeamCapValue {
  team: string;
  paid: number;
  worth: number;
  surplus: number;
  /** Dollars of play for each dollar of cap hit. */
  perDollar: number;
  /** Half the 90% range of perDollar, from the model's uncertainty about each player. */
  margin: number;
  players: number;
  estimated: number;
  rank: number;
  /** The players who bring the most beyond their cap hit, best first. */
  top: CapValuePlayer[];
}

export const surplusOf = (p: CapValuePlayer) => Number(p.value) - Number(p.cap_hit);

/** Teams from the most to the least value for each dollar. */
export function teamCapValues(players: CapValuePlayer[], f: CapFilter): TeamCapValue[] {
  const byTeam = new Map<string, CapValuePlayer[]>();
  for (const p of players) {
    if (f.position && p.position_group !== f.position) continue;
    if (f.noEntryLevel && (p.entry_level || p.estimated)) continue;
    const list = byTeam.get(p.team_abbrev);
    if (list) list.push(p);
    else byTeam.set(p.team_abbrev, [p]);
  }
  const rows = [...byTeam].map(([team, list]) => {
    const paid = list.reduce((s, p) => s + Number(p.cap_hit), 0);
    const worth = list.reduce((s, p) => s + Number(p.value), 0);
    // The misses on single players partly cancel out, so they add up as squares.
    const margin = Math.sqrt(list.reduce((s, p) => s + Number(p.value_margin) ** 2, 0));
    return {
      team, paid, worth, surplus: worth - paid, perDollar: worth / paid, margin: margin / paid,
      players: list.length,
      estimated: list.filter((p) => p.estimated).length,
      rank: 0,
      top: list.filter((p) => surplusOf(p) > 0).sort((a, b) => surplusOf(b) - surplusOf(a)).slice(0, 2),
    };
  });
  rows.sort((a, b) => b.perDollar - a.perDollar || a.team.localeCompare(b.team));
  return rows.map((r, i) => ({ ...r, rank: i + 1 }));
}

export type SortKey = "perDollar" | "surplus" | "worth" | "paid";

export function sortTeams(rows: TeamCapValue[], key: SortKey): TeamCapValue[] {
  return [...rows].sort((a, b) => b[key] - a[key] || a.rank - b.rank);
}

/** The league as one team: what a dollar of cap hit buys on average. */
export function leaguePerDollar(rows: TeamCapValue[]): number {
  return rows.reduce((s, r) => s + r.worth, 0) / rows.reduce((s, r) => s + r.paid, 0);
}

export function median(values: number[]): number {
  const v = [...values].sort((a, b) => a - b);
  const mid = v.length >> 1;
  return v.length % 2 ? v[mid] : (v[mid - 1] + v[mid]) / 2;
}

/** "$1.32" */
export const perDollarText = (v: number) => `$${v.toFixed(2)}`;

export interface Axis {
  lo: number;
  hi: number;
  ticks: number[];
}

/** A money axis around the data, with round ticks: the teams are too close together to start at $0. */
export function closeAxis(values: number[], maxTicks: number): Axis {
  const min = Math.min(...values);
  const max = Math.max(...values);
  const pad = Math.max((max - min) * 0.08, 500_000);
  const lo = Math.max(0, min - pad);
  const hi = max + pad;
  const step = [1, 2, 5, 10, 20, 50].map((m) => m * 1_000_000).find((s) => (hi - lo) / s <= maxTicks) ?? 100_000_000;
  const ticks: number[] = [];
  for (let t = Math.ceil(lo / step) * step; t <= hi; t += step) ticks.push(t);
  return { lo, hi, ticks };
}

/** Where the line worth = slope × paid crosses the plot, or null when it stays outside. */
export function lineInside(slope: number, x: Axis, y: Axis): { x1: number; y1: number; x2: number; y2: number } | null {
  const x1 = Math.max(x.lo, y.lo / slope);
  const x2 = Math.min(x.hi, y.hi / slope);
  return x1 < x2 ? { x1, y1: x1 * slope, x2, y2: x2 * slope } : null;
}
