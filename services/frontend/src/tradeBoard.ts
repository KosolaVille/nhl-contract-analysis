import type { TeamFit, TradeCandidate } from "./api";

export const STANCE: Record<TradeCandidate["stance"], { label: string; title: string }> = {
  shopping: { label: "Being shopped", title: "His team is reported to be trying to trade him" },
  listening: { label: "Team listening", title: "His team is reported to take calls or be open to a trade" },
  mentioned: { label: "Named in reports", title: "The press has named him, but his team is undecided or its stance is unclear" },
  resisting: { label: "Not for sale", title: "The team or the player is reported to say no" },
};

export interface BoardFilter {
  position?: string; // F, D or G
  team?: string; // plays there, or linked there
  rentals?: boolean;
}

const group = (position: string | null) => (position === "D" || position === "G" ? position : "F");

export function filterBoard(players: TradeCandidate[], f: BoardFilter): TradeCandidate[] {
  return players.filter(
    (p) =>
      (!f.position || group(p.position) === f.position) &&
      (!f.team || p.team === f.team || p.linked.includes(f.team)) &&
      (!f.rentals || p.pending_ufa),
  );
}

/** Teams that appear on the board, as sellers or as linked buyers. */
export function boardTeams(players: TradeCandidate[]): string[] {
  return [...new Set(players.flatMap((p) => [p.team, ...p.linked]))].sort();
}

/** Whole days from today to the deadline day; 0 on the day, negative after it. */
export function daysTo(deadline: string, today = new Date()): number {
  const [y, m, d] = deadline.split("-").map(Number);
  return Math.round((Date.UTC(y, m - 1, d) - Date.UTC(today.getFullYear(), today.getMonth(), today.getDate())) / 86_400_000);
}

/** "2026-12-18" -> "Dec 18", whatever the visitor's time zone. */
export function shortDate(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
}

export function likelihoodClass(pct: number): string {
  return pct >= 60 ? "lk-high" : pct >= 35 ? "lk-mid" : "lk-low";
}

const POSITION: Record<string, string> = { C: "at center", L: "on the wing", R: "on the wing", D: "on defense", G: "in goal" };

function ordinal(n: number): string {
  const tail = n % 100 >= 11 && n % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[n % 10] ?? "th");
  return `${n}${tail}`;
}

/** "is in a playoff spot, ranks 23rd on defense and has the cap room" */
export function fitReason(f: TeamFit, position: string | null): string {
  const place = f.playoff_share > 0.55 ? "is in a playoff spot" : f.playoff_share >= 0.3 ? "is close to a playoff spot" : "is out of the playoffs now";
  const room = {
    full: " and has the cap room",
    retained: " and has the cap room if his team keeps part of the salary",
    unknown: "",
  }[f.room];
  return `${place}${room ? "," : " and"} ranks ${ordinal(f.rank)} in the league ${POSITION[position ?? ""] ?? "at his position"}${room}`;
}
