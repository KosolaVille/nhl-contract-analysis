import type { TeamGrade } from "../api";

const PARTS = [
  { key: "bargains", label: "Bargain", cls: "cat-bargain" },
  { key: "good_value", label: "Good value", cls: "cat-good" },
  { key: "fair", label: "Fair", cls: "cat-fair" },
  { key: "overpays", label: "Overpay", cls: "cat-overpay" },
  { key: "dead_money", label: "Dead money", cls: "cat-dead" },
] as const;

/** One stacked bar showing how a team's valued contracts split across the ratings. */
export function CategoryMix({ grade }: { grade: TeamGrade }) {
  const total = PARTS.reduce((s, p) => s + grade[p.key], 0);
  if (total === 0) return null;
  return (
    <div className="cat-mix">
      <div className="cat-mix-bar" role="img" aria-label={PARTS.map((p) => `${grade[p.key]} ${p.label}`).join(", ")}>
        {PARTS.filter((p) => grade[p.key] > 0).map((p) => (
          <span key={p.key} className={`cat-mix-seg ${p.cls}`} style={{ flexGrow: grade[p.key] }} title={`${p.label}: ${grade[p.key]}`} />
        ))}
      </div>
      <ul className="cat-mix-legend">
        {PARTS.map((p) => (
          <li key={p.key} className={grade[p.key] === 0 ? "zero" : undefined}>
            <span className={`dot ${p.cls}`} />
            <strong>{grade[p.key]}</strong> {p.label}
          </li>
        ))}
      </ul>
    </div>
  );
}
