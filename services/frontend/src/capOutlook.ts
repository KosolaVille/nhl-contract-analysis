// Team cap outlook table helpers. Pure, unit-tested in capOutlook.test.ts.
import type { CapOutlookPlayer } from "./api";

export const POSITION_GROUPS = [
  { key: "F", label: "Forwards", codes: ["C", "L", "R"] },
  { key: "D", label: "Defense", codes: ["D"] },
  { key: "G", label: "Goalies", codes: ["G"] },
] as const;

/** Players in position groups, empty groups left out, the API's order kept inside each. */
export function groupByPosition(players: CapOutlookPlayer[]) {
  return POSITION_GROUPS.map((g) => ({
    ...g,
    rows: players.filter((p) => (g.codes as readonly string[]).includes(p.position ?? "")),
  })).filter((g) => g.rows.length > 0);
}

export type Cell =
  | { kind: "hit"; capHit: string; last: boolean }
  | { kind: "free"; status: "UFA" | "RFA" | "FA" }
  | { kind: "empty" };

/** What one season's cell shows: the cap hit, the free-agent status in the first season
 * after the deal ends, or nothing. */
export function cellFor(p: CapOutlookPlayer, seasons: number[], i: number): Cell {
  const hit = p.cap_hits[i];
  if (hit !== null && hit !== undefined) return { kind: "hit", capHit: hit, last: seasons[i] === p.end_season };
  const prev = i > 0 ? p.cap_hits[i - 1] : null;
  if (prev !== null && prev !== undefined && seasons[i - 1] === p.end_season) {
    const st = p.expiry_status === "UFA" || p.expiry_status === "RFA" ? p.expiry_status : "FA";
    return { kind: "free", status: st };
  }
  return { kind: "empty" };
}

// What a roster player without a contract on file is assumed to cost: most are entry-level or
// depth deals, close to the league minimum.
export const EST_CAP_HIT = 900_000;

export interface Estimate {
  n: number;
  amount: number;
}
export const NO_ESTIMATE: Estimate = { n: 0, amount: 0 };

/** The assumed cost, in the i-th season, of roster players without a contract on file. A player
 * whose signed extension already covers that season is left out: his real cap hit is counted. */
export function estimateMissing(missing: number[], players: CapOutlookPlayer[], i: number): Estimate {
  const known = new Set(players.filter((p) => p.cap_hits[i] != null).map((p) => p.player_id));
  const n = missing.filter((id) => !known.has(id)).length;
  return { n, amount: n * EST_CAP_HIT };
}

/** Cap space once the estimate is taken off; null when the cap is not known. */
export function spaceAfter(space: string | null, estimate: Estimate): number | null {
  return space === null ? null : Number(space) - estimate.amount;
}

/** Sum of the group's cap hits per season. */
export function groupTotals(rows: CapOutlookPlayer[], n: number): number[] {
  return Array.from({ length: n }, (_, i) => rows.reduce((s, r) => s + Number(r.cap_hits[i] ?? 0), 0));
}
