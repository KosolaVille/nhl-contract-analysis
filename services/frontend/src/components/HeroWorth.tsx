import type { CSSProperties } from "react";
import type { Category } from "../api";
import { money } from "../format";
import { payVerdict } from "../payVerdict";
import { CategoryBadge } from "./ValueTable";

/** Pay against worth in the player page's head: the verdict in words and two bars on one scale. */
export function HeroWorth({ paid, worth, surplus, category, period, until }: {
  paid: number | null;
  worth: number | null;
  surplus: number | null;
  category: Category | null;
  period: string;
  until: string | null;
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
  const foot = [worth !== null && period, until && `Signed through ${until}`].filter(Boolean).join(" · ");
  return (
    <div className="hero-worth">
      {category && surplus !== null && (
        <p className="hw-verdict">{payVerdict(category, surplus)} <CategoryBadge category={category} /></p>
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
