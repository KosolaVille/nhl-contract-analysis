// Geometry and wording for the front page's pay vs. value chart. Pure, unit-tested in payValue.test.ts.
import type { ContractValueRow } from "./api";

export interface Highlight {
  position: string;
  team: string;
  category: string;
  status: string;
}

/** What a dot needs besides its place: a key, a name for its label and a signed size to rank it by. */
export type DotRow = Pick<ContractValueRow, "contract_id" | "first_name" | "last_name" | "surplus">;

export interface Dot<R extends DotRow = ContractValueRow> {
  row: R;
  x: number;
  y: number;
}

export interface PlotBox {
  left: number;
  top: number;
  width: number;
  height: number;
}

const M = 1_000_000;

/** A money axis from $0: ends just past the largest value, so the edge dots are not cut. */
export function moneyAxis(max: number, step = 5 * M): { hi: number; ticks: number[] } {
  const hi = Math.max(step, max * 1.05);
  const ticks: number[] = [];
  for (let t = 0; t <= hi; t += step) ticks.push(t);
  return { hi, ticks };
}

export function isHighlighted(r: ContractValueRow, h: Highlight): boolean {
  return (
    (!h.position || r.position_group === h.position) &&
    (!h.team || r.team_abbrev === h.team) &&
    (!h.category || r.category === h.category) &&
    (!h.status || r.signing_status === h.status)
  );
}

export function placeDots(rows: ContractValueRow[], box: PlotBox, xHi: number, yHi: number): Dot[] {
  return rows.map((row) => ({
    row,
    x: box.left + (Number(row.cap_hit) / xHi) * box.width,
    y: box.top + (1 - Number(row.value) / yHi) * box.height,
  }));
}

/** The dot closest to the pointer, or null when none is within `reach` pixels. */
export function nearestDot<R extends DotRow>(dots: Dot<R>[], x: number, y: number, reach: number): Dot<R> | null {
  let best: Dot<R> | null = null;
  let bestD = reach * reach;
  for (const d of dots) {
    const dist = (d.x - x) ** 2 + (d.y - y) ** 2;
    if (dist <= bestD) {
      best = d;
      bestD = dist;
    }
  }
  return best;
}

export interface DotLabel {
  id: number;
  text: string;
  x: number;
  y: number;
  anchor: "start" | "end" | "middle";
}

interface Rect {
  x0: number;
  x1: number;
  y0: number;
  y1: number;
}
const LABEL_H = 13;
const CHAR_W = 6.6;
const overlaps = (a: Rect, b: Rect) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;

/** Best, worst, second best, second worst, ...: both sides of the line get names. */
function fromBothEnds<R extends DotRow>(dots: Dot<R>[]): Dot<R>[] {
  const sorted = [...dots].sort((a, b) => Number(b.row.surplus) - Number(a.row.surplus));
  const out: Dot<R>[] = [];
  for (let i = 0, j = sorted.length - 1; i <= j; i++, j--) {
    out.push(sorted[i]);
    if (i < j) out.push(sorted[j]);
  }
  return out;
}

/** Last names for the largest surpluses and overpays ("Q. Hughes" when two share a name). A name that would cover another name or
 * a dot is moved to another side of its dot, and left out if no side is free. */
export function layoutLabels<R extends DotRow>(dots: Dot<R>[], box: PlotBox, max: number, r: number): DotLabel[] {
  const seen = new Map<string, number>();
  for (const d of dots) seen.set(d.row.last_name, (seen.get(d.row.last_name) ?? 0) + 1);
  const taken: Rect[] = [];
  const out: DotLabel[] = [];
  for (const d of fromBothEnds(dots)) {
    if (out.length >= max) break;
    const text = seen.get(d.row.last_name)! > 1 ? `${d.row.first_name[0]}. ${d.row.last_name}` : d.row.last_name;
    const w = text.length * CHAR_W;
    const gap = r + 4;
    const sides: { anchor: DotLabel["anchor"]; x: number; mid: number; x0: number }[] = [
      { anchor: "start", x: d.x + gap, mid: d.y, x0: d.x + gap },
      { anchor: "end", x: d.x - gap, mid: d.y, x0: d.x - gap - w },
      { anchor: "middle", x: d.x, mid: d.y - gap - LABEL_H / 2, x0: d.x - w / 2 },
      { anchor: "middle", x: d.x, mid: d.y + gap + LABEL_H / 2, x0: d.x - w / 2 },
    ];
    for (const s of sides) {
      const rect = { x0: s.x0, x1: s.x0 + w, y0: s.mid - LABEL_H / 2, y1: s.mid + LABEL_H / 2 };
      const inside = rect.x0 >= box.left && rect.x1 <= box.left + box.width && rect.y0 >= box.top && rect.y1 <= box.top + box.height;
      const free =
        !taken.some((t) => overlaps(rect, t)) &&
        !dots.some((o) => o !== d && overlaps(rect, { x0: o.x - r, x1: o.x + r, y0: o.y - r, y1: o.y + r }));
      if (inside && free) {
        taken.push(rect);
        out.push({ id: d.row.contract_id, text, x: s.x, y: s.mid + 4, anchor: s.anchor });
        break;
      }
    }
  }
  return out;
}

/** How many of the contracts are worth more than they cost. */
export function countAbove(rows: ContractValueRow[]): number {
  return rows.filter((r) => Number(r.surplus) > 0).length;
}
