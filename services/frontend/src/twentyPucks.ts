// "Twenty pucks": the value's uncertainty as twenty equally likely answers. Pure, unit-tested in
// twentyPucks.test.ts. People read a count of dots more exactly than a range or a curve
// (Kay et al. 2016, "When (ish) is My Bus?").

/** Standard normal quantiles of 1/40, 3/40 ... 19/40; the upper half mirrors them. */
const Z = [1.96, 1.4395, 1.1503, 0.9346, 0.7554, 0.5978, 0.4538, 0.3186, 0.1891, 0.0627];
const Z90 = 1.645; // the interval the site shows is two-sided 90 %, as in services/model valuation.py

const ROUNDING = 1_000;

/** Twenty values, smallest first: the estimate and its spread, as in the model. The model cuts the range at
    the league's lowest and highest salary, so the shorter side is a cut one: pucks past it pile up there. */
export function twentyValues(value: number, low: number, high: number): number[] {
  const [down, up] = [value - low, high - value];
  const sd = Math.max(down, up) / Z90;
  const floor = up - down > ROUNDING ? low : -Infinity;
  const ceiling = down - up > ROUNDING ? high : Infinity;
  return [...Z.map((z) => -z), ...[...Z].reverse()].map((z) => Math.min(ceiling, Math.max(floor, value + z * sd)));
}

export interface PuckChart {
  /** How many of the twenty are worth the cap hit or more. */
  covers: number;
  /** The estimate is held at the highest salary, so the real count is this or more. */
  atLeast: boolean;
  /** Pucks per column, left to right. */
  columns: number[];
  /** The first column at or over the cap hit: every puck from there on covers it. */
  capColumn: number;
  /** The value at the left edge, and the width of a column. */
  start: number;
  step: number;
}

const COLUMNS = 24;

/** Null when the range is a point (seasons already played), or when the estimate is held at the minimum salary:
    the model's own centre is then somewhere below it, and the count would flatter the contract. */
export function puckChart(value: number, low: number, high: number, capHit: number): PuckChart | null {
  if (high - low < 100_000 || (value - low <= ROUNDING && capHit > low)) return null;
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
  const covers = values.filter((v) => v >= capHit).length;
  return { covers, atLeast: high - value <= ROUNDING && covers < 20, columns, capColumn: -first, start: capHit + first * step, step };
}
