// Summer cap simulator helpers (team page). Pure, unit-tested in capSimulator.test.ts.
import type { CapOutlook, NextContractRow } from "./api";
import { POSITION_GROUPS } from "./capOutlook";

export const ROSTER_MAX = 23; // the most players an NHL team can carry before the trade deadline

export interface Price {
  aav: number;
  term: number;
  basis: "likely" | "deserved"; // deserved only when the model has no likely deal for him
}

/** What a player costs: the likely deal with his own team or with a new one. Goalies have one
 * likely deal for both; a few players with too little NHL data have only a deserved one. */
export function priceFor(r: NextContractRow, own: boolean): Price {
  const split = own ? [r.likely_stay_aav, r.likely_stay_term] : [r.likely_new_aav, r.likely_new_term];
  for (const [aav, term] of [split, [r.likely_aav, r.likely_term]]) {
    if (aav != null && term != null) return { aav: Number(aav), term: Number(term), basis: "likely" };
  }
  return { aav: Number(r.deserved_aav), term: r.deserved_term, basis: "deserved" };
}

export interface Option extends Price {
  row: NextContractRow;
  own: boolean;
}

/** Can the next season be simulated: its cap is known and the model's free agents are those of
 * the summer right before it. */
export function canSimulate(outlook: CapOutlook, modelSeason: number | undefined): boolean {
  const [now, next] = outlook.seasons;
  return next != null && next.salary_cap_upper !== null && now.season_id === modelSeason;
}

/** Expiring players the model has no price for: they cannot be offered, so the page says so. */
export function countUnpriced(outlook: CapOutlook, own: Option[]): number {
  const priced = new Set(own.map((o) => o.row.player_id));
  return outlook.players.filter((p) => p.cap_hits[0] != null && p.cap_hits[1] == null && !priced.has(p.player_id)).length;
}

/** The team's own expiring players and the other teams' UFAs, the most expensive first.
 * Other teams' RFAs are left out: their teams can match an offer. So is anyone already on next
 * season's books: an extension approved after the last model run is there but still in `rows`. */
export function buildOptions(rows: NextContractRow[], outlook: CapOutlook): { own: Option[]; market: Option[] } {
  const team = outlook.team_abbrev;
  const signed = new Set(outlook.players.filter((p) => p.cap_hits[1] != null).map((p) => p.player_id));
  const all = rows
    .filter((row) => !signed.has(row.player_id))
    .map((row) => {
      const own = row.team_abbrev === team;
      return { row, own, ...priceFor(row, own) };
    })
    .sort((a, b) => b.aav - a.aav || a.row.player_id - b.row.player_id);
  return { own: all.filter((o) => o.own), market: all.filter((o) => !o.own && o.row.fa_status === "UFA") };
}

/** "8480800,8475883" from the address bar; anything that is not a player id is dropped. */
export function parseIds(param: string | null): number[] {
  const ids = (param ?? "").split(",").map(Number).filter((n) => Number.isInteger(n) && n > 0);
  return [...new Set(ids)];
}

export function toggleId(ids: number[], id: number): number[] {
  return ids.includes(id) ? ids.filter((i) => i !== id) : [...ids, id];
}

export interface Plan {
  cap: number;
  committed: number; // already under contract next season
  own: number; // added by re-signing
  market: number; // added by free agents
  total: number;
  space: number;
  roster: number;
  openSpots: number;
  perSpot: number | null; // space left for each open spot, null when there is none of either
  positions: { key: string; label: string; n: number }[];
}

/** Next season's books with the picked players added, or null if its cap is not known. */
export function plan(outlook: CapOutlook, picked: Option[]): Plan | null {
  const next = outlook.seasons[1];
  if (!next || next.salary_cap_upper === null) return null;
  const sum = (own: boolean) => picked.filter((o) => o.own === own).reduce((s, o) => s + o.aav, 0);
  const cap = Number(next.salary_cap_upper);
  const committed = Number(next.committed);
  const own = sum(true);
  const market = sum(false);
  const total = committed + own + market;
  const space = cap - total;
  const roster = next.n_contracts + picked.length;
  const openSpots = Math.max(0, ROSTER_MAX - roster);
  const codes = [
    ...outlook.players.filter((p) => p.cap_hits[1] != null).map((p) => p.position),
    ...picked.map((o) => o.row.position),
  ];
  return {
    cap, committed, own, market, total, space, roster, openSpots,
    perSpot: openSpots > 0 && space > 0 ? space / openSpots : null,
    positions: POSITION_GROUPS.map((g) => ({
      key: g.key, label: g.label, n: codes.filter((c) => (g.codes as readonly string[]).includes(c ?? "")).length,
    })),
  };
}

/** Accents and case do not matter when looking for a name. */
export function matchesName(r: NextContractRow, query: string): boolean {
  const plain = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  return plain(`${r.first_name} ${r.last_name}`).includes(plain(query.trim()));
}
