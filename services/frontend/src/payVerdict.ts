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

/** "5 seasons", "2.4 seasons", "1 season": the contract's seasons counted, missed ones left out. */
function seasonsText(n: string): string {
  const years = Math.round(Number(n) * 10) / 10;
  return `${years} ${years === 1 ? "season" : "seasons"}`;
}

const PERIOD: Record<Exclude<ViewId, "projection">, (seasons: string) => string> = {
  contract: (n) => `Per season over the whole contract, ${seasonsText(n)}`,
  to_date: (n) => `Per season over the ${seasonsText(n)} played so far`,
  season: () => "This season's own play, at its pace",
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
      : picked && view !== "projection" ? PERIOD[view](picked.seasons)
      : `${v.season_id ? season(v.season_id) : "This season"} projection`,
  };
}
