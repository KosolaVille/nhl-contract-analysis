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

/** Sum of the group's cap hits per season. */
export function groupTotals(rows: CapOutlookPlayer[], n: number): number[] {
  return Array.from({ length: n }, (_, i) => rows.reduce((s, r) => s + Number(r.cap_hits[i] ?? 0), 0));
}
