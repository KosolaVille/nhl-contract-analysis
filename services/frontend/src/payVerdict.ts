import type { Category } from "./api";
import { moneyShort } from "./format";

/** The player page's headline. A "Fair" rating is called fair whatever small gap is left; the bars show it. */
export function payVerdict(category: Category, surplus: number): string {
  if (category === "Fair" || surplus === 0) return "Paid about what he is worth";
  return `Paid ${moneyShort(Math.abs(surplus))} ${surplus > 0 ? "less" : "more"} than he is worth`;
}
