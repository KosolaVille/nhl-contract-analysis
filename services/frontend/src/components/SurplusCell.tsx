import { categoryClass, signedMoney, signedMoneyShort, surplusBarWidth } from "../format";

/** Surplus as a signed number with a small diverging bar: green to the right, red to the left of zero. */
export function SurplusCell({ surplus, category }: { surplus: string | number; category?: string | null }) {
  const n = Number(surplus);
  const width = surplusBarWidth(n);
  return (
    <td className={`num surplus-cell ${n >= 0 ? "pos" : "neg"}`}>
      <span className="surplus-wrap">
        <span className="surplus-track" aria-hidden="true">
          <span className={`surplus-fill ${n >= 0 ? "up" : "down"}`} style={{ width: `${width / 2}%` }} />
        </span>
        {category && <span className={`surplus-dot ${categoryClass(category)}`} title={category} aria-label={category} />}
        <span className="surplus-num full">{signedMoney(n)}</span>
        <span className="surplus-num short" aria-hidden="true">{signedMoneyShort(n)}</span>
      </span>
    </td>
  );
}

/** Surplus as a short signed figure, for compact lists. */
export function SurplusBadge({ surplus }: { surplus: string | number }) {
  const n = Number(surplus);
  return <strong className={`surplus-badge ${n >= 0 ? "pos" : "neg"}`}>{signedMoneyShort(n)}</strong>;
}
