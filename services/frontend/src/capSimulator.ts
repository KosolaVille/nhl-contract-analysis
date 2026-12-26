// Summer cap simulator helpers (team page). Pure, unit-tested in capSimulator.test.ts.
import type { CapOutlook, NextContractRow } from "./api";
import { NO_ESTIMATE, POSITION_GROUPS, type Estimate } from "./capOutlook";

export const ROSTER_MAX = 23; // the most players an NHL team can carry before the trade deadline

export interface Price {
  aav: number;
  term: number;
  basis: "likely" | "deserved" | "custom"; // deserved only when the model has no likely deal, custom = set by the visitor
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
  model?: Deal; // the model's deal, when basis is custom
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

export interface Deal {
  aav: number;
  term: number;
}

/** What a visitor may type: from the league minimum (2027-28) to 20% of the cap, the most one
 * player can get; seven years with his own team, six with a new one. */
export function dealLimits(cap: number, own: boolean) {
  return { min: 900_000, max: Math.floor((cap * 0.2) / 1000) * 1000, maxTerm: own ? 7 : 6 };
}
export type DealLimits = ReturnType<typeof dealLimits>;

const inLimits = (d: Deal, l: DealLimits) => d.aav >= l.min && d.aav <= l.max && d.term >= 1 && d.term <= l.maxTerm;

/** "19.5" or "19,5", in millions, as dollars to the nearest thousand; null when it is not an
 * amount a contract can have. */
export function parseMillions(text: string, limits: DealLimits): number | null {
  const t = text.trim().replace(",", ".");
  if (!/^(\d+(\.\d*)?|\.\d+)$/.test(t)) return null;
  const aav = Math.round(Number(t) * 1000) * 1000;
  return aav >= limits.min && aav <= limits.max ? aav : null;
}

export interface Pick {
  id: number;
  deal: Deal | null; // the visitor's own deal; null = the model's
}

/** The address bar's "8480800,8475883_19500x6": player ids, each with the visitor's own deal
 * (thousands of dollars x years) if he set one. Anything else is dropped. */
export function parsePicks(param: string | null): Pick[] {
  const picks = new Map<number, Pick>();
  for (const part of (param ?? "").split(",")) {
    const m = /^(\d+)(?:_(\d+)x(\d))?$/.exec(part);
    const id = Number(m?.[1]);
    if (!m || !id || picks.has(id)) continue;
    picks.set(id, { id, deal: m[2] ? { aav: Number(m[2]) * 1000, term: Number(m[3]) } : null });
  }
  return [...picks.values()];
}

export function formatPicks(picks: Pick[]): string {
  return picks.map((p) => (p.deal ? `${p.id}_${Math.round(p.deal.aav / 1000)}x${p.deal.term}` : String(p.id))).join(",");
}

/** Signs the player, or changes the deal of one already signed, in his place on the list. */
export function setPick(picks: Pick[], pick: Pick): Pick[] {
  return picks.some((p) => p.id === pick.id) ? picks.map((p) => (p.id === pick.id ? pick : p)) : [...picks, pick];
}

/** The option at the visitor's own price. A deal outside the limits (an edited address) is ignored. */
export function withDeal(o: Option, deal: Deal | null | undefined, cap: number): Option {
  if (!deal || !inLimits(deal, dealLimits(cap, o.own))) return o;
  return { ...o, ...deal, basis: "custom", model: { aav: o.aav, term: o.term } };
}

export interface Plan {
  cap: number;
  committed: number; // already under contract next season
  estimated: number; // assumed for roster players without a contract on file
  own: number; // added by re-signing
  market: number; // added by free agents
  total: number;
  space: number;
  roster: number;
  openSpots: number;
  perSpot: number | null; // space left for each open spot, null when there is none of either
  positions: { key: string; label: string; n: number }[];
}

/** Next season's books with the picked players added, or null if its cap is not known. Players
 * without a contract on file are assumed to stay at the estimated cost. */
export function plan(outlook: CapOutlook, picked: Option[], estimate: Estimate = NO_ESTIMATE): Plan | null {
  const next = outlook.seasons[1];
  if (!next || next.salary_cap_upper === null) return null;
  const sum = (own: boolean) => picked.filter((o) => o.own === own).reduce((s, o) => s + o.aav, 0);
  const cap = Number(next.salary_cap_upper);
  const committed = Number(next.committed);
  const own = sum(true);
  const market = sum(false);
  const total = committed + estimate.amount + own + market;
  const space = cap - total;
  const roster = next.n_contracts + estimate.n + picked.length;
  const openSpots = Math.max(0, ROSTER_MAX - roster);
  const codes = [
    ...outlook.players.filter((p) => p.cap_hits[1] != null).map((p) => p.position),
    ...picked.map((o) => o.row.position),
  ];
  return {
    cap, committed, estimated: estimate.amount, own, market, total, space, roster, openSpots,
    perSpot: openSpots > 0 && space > 0 ? space / openSpots : null,
    positions: POSITION_GROUPS.map((g) => ({
      key: g.key, label: g.label, n: codes.filter((c) => (g.codes as readonly string[]).includes(c ?? "")).length,
    })),
  };
}

/** Accents, case, punctuation and the order of the words do not matter when looking for a name
 * (the player search works the same way: name_words in services/api). */
export function matchesName(r: NextContractRow, query: string): boolean {
  const letters: Record<string, string> = { ø: "o", ł: "l", đ: "d" }; // not accented forms of a plain letter
  const plain = (s: string) =>
    s.normalize("NFD").toLowerCase().replace(/[øłđ]/g, (c) => letters[c]).replace(/[\s-]+/g, " ").replace(/[^a-z0-9 ]/g, "");
  const name = plain(`${r.first_name} ${r.last_name}`);
  return plain(query).split(/\s+/).every((word) => name.includes(word));
}
