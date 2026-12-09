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
