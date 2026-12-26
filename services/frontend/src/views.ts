import type { PlayerValue } from "./api";
import type { ViewId } from "./explain";

/** The periods a contract can be judged over. The front page and the player page offer the same ones. */
export const VIEWS: { id: ViewId; label: string; title: string }[] = [
  { id: "contract", label: "Whole contract", title: "The whole contract: seasons played as they happened, the rest projected with the aging curve, per season" },
  { id: "projection", label: "Projection", title: "Full-season projection: this season blended with the last three" },
  { id: "season", label: "This season", title: "Only this season's own play, at its pace, against this season's cap hit" },
  { id: "to_date", label: "Contract so far", title: "The seasons played under this contract, as they happened, per season" },
];

/** The periods this player has numbers for, and the one to show: the asked one, else the projection. */
export function playerViews(v: PlayerValue | null | undefined, asked: string | null): { views: ViewId[]; view: ViewId } {
  const views = VIEWS.map((x) => x.id).filter((x) => v?.status === "valued" && (x === "projection" || Boolean(v.views[x])));
  const wanted = asked && VIEWS.some((x) => x.id === asked) ? asked : "contract";
  return { views, view: views.find((x) => x === wanted) ?? "projection" };
}
