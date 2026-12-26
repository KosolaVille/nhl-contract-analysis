import type { CSSProperties } from "react";
import type { ViewId } from "../explain";
import { money } from "../format";
import { payVerdict, type HeroNumbers } from "../payVerdict";
import { VIEWS } from "../views";
import { CategoryBadge } from "./ValueTable";

/** Pay against worth in the player page's head: the verdict in words and two bars on one scale. */
export function HeroWorth({ paid, worth, surplus, category, period, until, views, view, onView }: HeroNumbers & {
  until: string | null;
  /** The periods this player has numbers for, and the one shown. */
  views: ViewId[];
  view: ViewId;
  onView: (view: ViewId) => void;
}) {
  const longest = Math.max(paid ?? 0, worth ?? 0, 1);
  const bar = (label: string, amount: number, className: string) => (
    <div className={`hw-row ${className}`}>
      <dt>{label}</dt>
      <dd>
        <span className="hw-bar" aria-hidden="true"><span style={{ "--w": Math.max(0, amount) / longest } as CSSProperties} /></span>
        <strong>{money(amount)}</strong>
      </dd>
    </div>
  );
  const foot = [period, until && `Signed through ${until}`].filter(Boolean).join(" · ");
  return (
    <div className="hero-worth">
      {views.length > 1 && (
        <div className="hw-views" role="group" aria-label="Judge the contract over">
          {VIEWS.filter((x) => views.includes(x.id)).map((x) => (
            <button key={x.id} type="button" title={x.title} aria-pressed={x.id === view} onClick={() => onView(x.id)}>{x.label}</button>
          ))}
        </div>
      )}
      {category && surplus !== null && (
        <p className="hw-verdict">{payVerdict(surplus)} <CategoryBadge category={category} /></p>
      )}
      {paid !== null && (
        <dl>
          {bar("Paid", paid, "hw-paid")}
          {worth !== null && bar("Worth", worth, "hw-value")}
        </dl>
      )}
      {foot && <p className="hw-foot">{foot}</p>}
    </div>
  );
}
