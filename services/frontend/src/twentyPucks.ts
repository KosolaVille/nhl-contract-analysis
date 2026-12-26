// "Twenty pucks": the value's uncertainty as twenty equally likely answers. Pure, unit-tested in
// twentyPucks.test.ts. People read a count of dots more exactly than a range or a curve
// (Kay et al. 2016, "When (ish) is My Bus?").

/** Standard normal quantiles of 1/40, 3/40 ... 19/40; the upper half mirrors them. */
const Z = [1.96, 1.4395, 1.1503, 0.9346, 0.7554, 0.5978, 0.4538, 0.3186, 0.1891, 0.0627];
const Z90 = 1.645; // the interval the site shows is two-sided 90 %, as in services/model valuation.py

/** Twenty values, smallest first. Each side of the estimate has its own spread, because the model's
    range is cut at the league's lowest and highest salary. */
export function twentyValues(value: number, low: number, high: number): number[] {
  return [...Z.map((z) => value - (z * (value - low)) / Z90), ...[...Z].reverse().map((z) => value + (z * (high - value)) / Z90)];
}

export interface PuckChart {
  /** How many of the twenty are worth the cap hit or more. */
  covers: number;
  /** Pucks per column, left to right. */
  columns: number[];
  /** The first column at or over the cap hit: every puck from there on covers it. */
  capColumn: number;
  /** The value at the left edge, and the width of a column. */
  start: number;
  step: number;
}

const COLUMNS = 24;

/** Null when the range is a point: seasons already played, or a value held at the minimum salary. */
export function puckChart(value: number, low: number, high: number, capHit: number): PuckChart | null {
  if (high - low < 100_000) return null;
  const values = twentyValues(value, low, high);
  const [min, max] = [values[0], values[19]];
  // About eleven columns for the pucks themselves, fewer when the cap hit is far from them.
  const step = Math.max((max - min) / 11, (Math.max(max, capHit) - Math.min(min, capHit)) / (COLUMNS - 2));
  // Columns are counted from the cap hit, so none of them holds pucks from both sides of it.
  const column = (v: number) => Math.floor((v - capHit) / step);
  const first = Math.min(column(min), -1);
  const last = Math.max(column(max), 0);
  const columns = Array.from({ length: last - first + 1 }, () => 0);
  for (const v of values) columns[column(v) - first]++;
  return { covers: values.filter((v) => v >= capHit).length, columns, capColumn: -first, start: capHit + first * step, step };
}
