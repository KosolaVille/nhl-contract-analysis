// Player cards and the comparison page: pure helpers, unit-tested in cards.test.ts.
import type { CardStats, PlayerCard } from "./api";
import { money, num, signedMoney, toi } from "./format";

/** NHL's in-game action photo of the player (wide, 1296x729). Not every player has one. */
export function actionShotUrl(playerId: number): string {
  return `https://assets.nhle.com/mugs/actionshots/1296x729/${playerId}.jpg`;
}

export type Rarity = "holo" | "foil" | "base" | "worn" | "faded" | "plain";

/** The card's finish follows the model's verdict on the contract: Bargain cards shine. */
export function rarity(category: string | null): Rarity {
  return (
    ({ Bargain: "holo", "Good value": "foil", Fair: "base", Overpay: "worn", "Dead money": "faded" } as const)[
      category ?? ""
    ] ?? "plain"
  );
}

export const isGoalie = (c: Pick<PlayerCard, "position">) => c.position === "G";

/** The four numbers on the front of the card. */
export function frontStats(c: PlayerCard): [string, string][] {
  const s = c.season;
  if (isGoalie(c)) {
    return [
      ["GP", intOr(s.games_played)],
      ["W", intOr(s.wins)],
      ["SV%", svPct(s.save_pct)],
      ["GAA", s.goals_against_avg === null ? "–" : num(s.goals_against_avg)],
    ];
  }
  return [
    ["GP", intOr(s.games_played)],
    ["G", intOr(s.goals)],
    ["A", intOr(s.assists)],
    ["P", intOr(s.points)],
  ];
}

function intOr(v: number | null | undefined): string {
  return v === null || v === undefined ? "–" : String(v);
}

/** ".915" — hockey writes save percentage without the leading zero. */
export function svPct(v: string | number | null | undefined): string {
  if (v === null || v === undefined || v === "") return "–";
  return Number(v).toFixed(3).replace(/^0/, "");
}

/** "?ids=1,2,3" -> [1, 2, 3]: positive integers, no repeats, at most `max`. */
export function parseIds(raw: string | null, max = 3): number[] {
  const out: number[] = [];
  for (const part of (raw ?? "").split(",")) {
    const n = Number(part.trim());
    if (Number.isInteger(n) && n > 0 && !out.includes(n)) out.push(n);
    if (out.length === max) break;
  }
  return out;
}

export type Scope = "season" | "career";

export interface CompareRow {
  label: string;
  title?: string;
  /** Formatted value per player, in the players' order. */
  values: string[];
  /** Raw numbers used for the bars and the leader; null where the player has none. */
  raw: (number | null)[];
  /** Index of the best value, or null when no one leads (missing data or a tie for everyone). */
  leader: number | null;
  /** Bar widths 0-100 relative to the largest value in the row. */
  bars: number[];
}

interface RowSpec {
  label: string;
  title?: string;
  pick: (s: CardStats, c: PlayerCard) => number | string | null | undefined;
  format: (v: number) => string;
  better: "high" | "low" | null;
  /** From the contract, not the stats: the same in both scopes. */
  contract?: boolean;
}

const SKATER_ROWS: RowSpec[] = [
  { label: "Games", pick: (s) => s.games_played, format: String, better: "high" },
  { label: "Goals", pick: (s) => s.goals, format: String, better: "high" },
  { label: "Assists", pick: (s) => s.assists, format: String, better: "high" },
  { label: "Points", pick: (s) => s.points, format: String, better: "high" },
  { label: "Points / 60", title: "Points per 60 minutes on ice, all situations", pick: (s) => s.points_per_60, format: (v) => v.toFixed(2), better: "high" },
  { label: "TOI / game", title: "Average time on ice per game", pick: (s) => s.toi_per_game_sec, format: (v) => toi(v), better: "high" },
  { label: "+/-", pick: (s) => s.plus_minus, format: (v) => (v > 0 ? `+${v}` : String(v)), better: "high" },
];
const GOALIE_ROWS: RowSpec[] = [
  { label: "Games", pick: (s) => s.games_played, format: String, better: "high" },
  { label: "Wins", pick: (s) => s.wins, format: String, better: "high" },
  { label: "Save %", pick: (s) => s.save_pct, format: (v) => svPct(v), better: "high" },
  { label: "GAA", title: "Goals against average (lower is better)", pick: (s) => s.goals_against_avg, format: (v) => v.toFixed(2), better: "low" },
  { label: "Shutouts", pick: (s) => s.shutouts, format: String, better: "high" },
];
const CONTRACT_ROWS: RowSpec[] = [
  { label: "Cap hit", pick: (_, c) => c.cap_hit, format: (v) => money(v), better: null, contract: true },
  { label: "Model value", title: "What the model thinks the play is worth per season, whole contract", pick: (_, c) => c.value, format: (v) => money(v), better: "high", contract: true },
  { label: "Surplus", title: "Model value minus cap hit, per season", pick: (_, c) => c.surplus, format: (v) => signedMoney(v), better: "high", contract: true },
];

/** The comparison table: one row per stat, with bars and the leader marked. */
export function compareRows(cards: PlayerCard[], scope: Scope): CompareRow[] {
  if (cards.length === 0) return [];
  const specs = [...(isGoalie(cards[0]) ? GOALIE_ROWS : SKATER_ROWS), ...CONTRACT_ROWS];
  return specs
    .map((spec) => {
      const raw = cards.map((c) => {
        const v = spec.pick(c[scope], c);
        return v === null || v === undefined || v === "" ? null : Number(v);
      });
      return {
        label: spec.label,
        title: spec.title,
        values: raw.map((v) => (v === null ? "–" : spec.format(v))),
        raw,
        leader: spec.better ? leaderOf(raw, spec.better) : null,
        bars: barsFor(raw, spec.better ?? "high"),
      };
    })
    .filter((r) => r.raw.some((v) => v !== null) || CONTRACT_ROWS.some((s) => s.label === r.label));
}

export function leaderOf(raw: (number | null)[], better: "high" | "low"): number | null {
  const present = raw.map((v, i) => [v, i] as const).filter((x): x is readonly [number, number] => x[0] !== null);
  if (present.length < 2) return null;
  const best = better === "high" ? Math.max(...present.map((x) => x[0])) : Math.min(...present.map((x) => x[0]));
  const at = present.filter((x) => x[0] === best);
  return at.length === 1 ? at[0][1] : null;
}

/** Bar widths 0-100. Higher-is-better rows scale to the largest value; lower-is-better rows
 * (GAA) give the best (smallest) value the full bar. */
export function barsFor(raw: (number | null)[], better: "high" | "low" = "high"): number[] {
  if (better === "low") {
    const present = raw.filter((v): v is number => v !== null && v > 0);
    const min = present.length ? Math.min(...present) : 0;
    return raw.map((v) => (v === null || v <= 0 || !min ? 0 : Math.max(3, (min / v) * 100)));
  }
  const max = Math.max(0, ...raw.map((v) => Math.abs(v ?? 0)));
  return raw.map((v) => (v === null || max === 0 ? 0 : Math.max(3, (Math.abs(v) / max) * 100)));
}

export type CardSort = "points" | "value" | "cap" | "name" | "number";

/** Deck order. The API already sends cards by points; the rest sort here. */
export function sortCards(cards: PlayerCard[], by: CardSort): PlayerCard[] {
  const out = [...cards];
  const n = (v: string | number | null | undefined) => (v === null || v === undefined ? -Infinity : Number(v));
  const name = (a: PlayerCard, b: PlayerCard) => a.last_name.localeCompare(b.last_name) || a.first_name.localeCompare(b.first_name);
  switch (by) {
    case "value":
      return out.sort((a, b) => n(b.surplus) - n(a.surplus) || name(a, b));
    case "cap":
      return out.sort((a, b) => n(b.cap_hit) - n(a.cap_hit) || name(a, b));
    case "name":
      return out.sort(name);
    case "number":
      return out.sort((a, b) => (a.sweater_number ?? 999) - (b.sweater_number ?? 999) || name(a, b));
    default:
      return out;
  }
}

/** Plain text of a Commons metadata field (the Artist field is HTML). */
export function stripHtml(html: string | undefined | null): string {
  if (!html) return "";
  return html.replace(/<[^>]*>/g, "").replace(/&amp;/g, "&").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/\s+/g, " ").trim();
}
