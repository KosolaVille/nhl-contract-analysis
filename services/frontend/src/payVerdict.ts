import type { Category, PlayerValue } from "./api";
import { moneyShort, season } from "./format";
import type { ViewId } from "./explain";

/** A gap to the cap hit under this reads as "about the same", as in explain.ts. */
const CLOSE = 500_000;

/** The player page's headline. The rating badge stands next to it. */
export function payVerdict(surplus: number): string {
  if (Math.abs(surplus) < CLOSE) return "Paid about what he is worth";
  return `Paid ${moneyShort(Math.abs(surplus))} ${surplus > 0 ? "less" : "more"} than he is worth`;
}

export interface HeroNumbers {
  paid: number | null;
  worth: number | null;
  surplus: number | null;
  category: Category | null;
  period: string;
}

const PERIOD: Record<Exclude<ViewId, "projection">, string> = {
  contract: "Per season over the whole contract",
  to_date: "Per season over the seasons played so far",
  season: "This season's own play, at its pace",
};

const NOTE: Record<Exclude<PlayerValue["status"], "valued">, string> = {
  goalie: "No goalie value yet",
  no_history: "Too few NHL games to value yet",
  no_contract: "No contract on file for this season",
};

/** The numbers of the picked view. A view without data for this player falls back to the projection, labelled as such. */
export function heroNumbers(v: PlayerValue | undefined, view: ViewId, currentCapHit: string | null): HeroNumbers {
  const picked = view === "projection" ? undefined : v?.views?.[view];
  const src = picked ?? v;
  const n = (x: string | null | undefined) => (x === null || x === undefined ? null : Number(x));
  const worth = n(src?.value);
  return {
    paid: n(src?.cap_hit) ?? n(currentCapHit),
    worth,
    surplus: n(src?.surplus),
    category: src?.category ?? null,
    period: !v ? ""
      : v.status !== "valued" ? NOTE[v.status]
      : picked && view !== "projection" ? PERIOD[view]
      : `${v.season_id ? season(v.season_id) : "This season"} projection`,
  };
}
