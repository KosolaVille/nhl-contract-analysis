// The team page's contract timeline. Pure, unit-tested in contractTimeline.test.ts.
import type { CapOutlookPlayer, Category, ContractValueRow } from "./api";

/** The most seasons the timeline shows: a contract lasts eight years at most. */
export const MAX_SEASONS = 8;

const startYear = (seasonId: number) => Math.floor(seasonId / 10000);
export const seasonFrom = (first: number, i: number) => {
  const y = startYear(first) + i;
  return y * 10000 + y + 1;
};

/** Seasons with the same cap hit in a row: one deal, or the first deal and then its extension. */
export interface Bar {
  /** Columns of the timeline, `to` included. */
  from: number;
  to: number;
  capHit: number;
  category: Category | null;
  /** The deal goes on past the last column. */
  goesOn: boolean;
}

export function timelineLength(players: CapOutlookPlayer[], first: number, known: number): number {
  const last = Math.max(...players.map((p) => startYear(p.end_season) - startYear(first) + 1), known);
  return Math.min(MAX_SEASONS, last);
}

/** `cap_hits` covers the next few seasons; the last one known runs on until the deal ends. */
export function barsOf(p: CapOutlookPlayer, first: number, n: number, value: ContractValueRow | undefined): Bar[] {
  const end = startYear(p.end_season) - startYear(first);
  const bars: Bar[] = [];
  for (let i = 0; i <= Math.min(end, n - 1); i++) {
    const open = bars[bars.length - 1];
    // An extension is a new bar even at the same price: the rating is for the deal in force only.
    const newDeal = value?.end_season === seasonFrom(first, i - 1);
    const hit = i < p.cap_hits.length ? p.cap_hits[i] : open?.to === i - 1 ? String(open.capHit) : null;
    if (hit === null) continue;
    if (open && open.to === i - 1 && open.capHit === Number(hit) && !newDeal) open.to = i;
    else {
      const rated = value && Number(value.cap_hit) === Number(hit) && value.end_season >= seasonFrom(first, i);
      bars.push({ from: i, to: i, capHit: Number(hit), category: rated ? value.category : null, goesOn: false });
    }
  }
  const lastBar = bars[bars.length - 1];
  if (lastBar && end > lastBar.to) lastBar.goesOn = true;
  return bars;
}

/** The most a player costs in any season shown, his extension included. */
export const topHit = (p: CapOutlookPlayer) => Math.max(0, ...p.cap_hits.map((h) => Number(h ?? 0)));

export function byCapHit(players: CapOutlookPlayer[]): CapOutlookPlayer[] {
  return [...players].sort((a, b) => topHit(b) - topHit(a));
}

/** Last names, with an initial when two players on the team share one (Vancouver's two Elias Petterssons: position too). */
export function shortName(p: CapOutlookPlayer, players: CapOutlookPlayer[]): string {
  const same = players.filter((x) => x.last_name === p.last_name);
  if (same.length < 2 || !p.first_name) return p.last_name;
  const twins = same.filter((x) => x.first_name?.[0] === p.first_name[0]).length > 1;
  return `${p.first_name[0]}. ${p.last_name}${twins && p.position ? ` (${p.position})` : ""}`;
}
