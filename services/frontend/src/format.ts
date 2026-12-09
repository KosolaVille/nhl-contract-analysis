// Display helpers. Pure functions, unit-tested in format.test.ts.

export function money(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "–";
  const n = Number(value);
  if (Math.abs(n) >= 1_000_000) return `$${(n / 1_000_000).toFixed(n % 1_000_000 === 0 ? 1 : 3).replace(/\.?0+$/, "")}M`;
  if (Math.abs(n) >= 1_000) return `$${Math.round(n / 1_000)}K`;
  return `$${n}`;
}

export function season(id: number): string {
  const y = Math.floor(id / 10000);
  return `${y}-${String(y + 1).slice(2)}`;
}

export function toi(seconds: string | number | null): string {
  if (seconds === null || seconds === "") return "–";
  const s = Math.round(Number(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export function pct(fraction: string | number | null, digits = 1): string {
  if (fraction === null || fraction === "") return "–";
  return `${(Number(fraction) * 100).toFixed(digits)}%`;
}

export function num(value: string | number | null, digits = 2): string {
  if (value === null || value === "") return "–";
  return Number(value).toFixed(digits);
}

export function age(birthDate: string | null, today = new Date()): number | null {
  if (!birthDate) return null;
  const b = new Date(birthDate);
  let a = today.getFullYear() - b.getFullYear();
  const m = today.getMonth() - b.getMonth();
  if (m < 0 || (m === 0 && today.getDate() < b.getDate())) a -= 1;
  return a;
}

export function positionName(code: string | null): string {
  return { C: "Center", L: "Left wing", R: "Right wing", D: "Defense", G: "Goalie" }[code ?? ""] ?? "–";
}

/** "+$4.2M" / "−$1.1M": surplus with an explicit sign. */
export function signedMoney(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "–";
  const n = Number(value);
  if (n === 0) return "$0";
  return `${n > 0 ? "+" : "−"}${money(Math.abs(n))}`;
}

const FACTOR_LABELS: Record<string, string> = {
  ev_offense: "Even-strength offense",
  ev_defense: "Even-strength defense",
  finishing: "Finishing",
  powerplay: "Power play",
  penalty_kill: "Penalty kill",
  penalties: "Penalties drawn/taken",
  puck: "Takeaways/giveaways",
  hd_defense: "High-danger defense",
  blocks: "Shot blocks",
  usage: "Tough minutes",
  aging: "Age curve",
  replacement: "Replacement level",
};

export function factorLabel(key: string): string {
  return FACTOR_LABELS[key] ?? key.replace(/_/g, " ");
}

/** CSS modifier for a category badge. */
export function categoryClass(category: string | null): string {
  return { Bargain: "cat-bargain", Fair: "cat-fair", Overpay: "cat-overpay", "Dead money": "cat-dead" }[category ?? ""] ?? "cat-fair";
}

/** CSS modifier for a team grade badge (A-F). */
export function gradeClass(grade: string | null | undefined): string {
  return { A: "grade-a", B: "grade-b", C: "grade-c", D: "grade-d", F: "grade-f" }[grade ?? ""] ?? "grade-c";
}
