// Geometry for the player page's season chart. Pure, unit-tested in seasonChart.test.ts.

export interface NiceScale {
  lo: number;
  hi: number;
  ticks: number[];
}

/** A zero-anchored axis with round steps covering [min, max] in about `count` ticks. */
export function niceScale(min: number, max: number, count = 4): NiceScale {
  const lo0 = Math.min(0, min);
  const hi0 = Math.max(0, max);
  const span = hi0 - lo0 || 1;
  const raw = span / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const lo = Math.floor(lo0 / step) * step;
  const hi = Math.max(Math.ceil(hi0 / step) * step, lo + step);
  const ticks: number[] = [];
  for (let t = lo; t <= hi + step / 2; t += step) ticks.push(Math.round(t * 1e6) / 1e6);
  return { lo, hi, ticks };
}

/** Map a value on the scale to a y pixel inside [top, top + height] (higher value = up). */
export function yOf(v: number, s: NiceScale, top: number, height: number): number {
  return top + ((s.hi - v) / (s.hi - s.lo)) * height;
}

/** Index of the largest value (first one on ties), or -1 if there is none. */
export function peakIndex(values: (number | null)[]): number {
  let best = -1;
  values.forEach((v, i) => {
    if (v !== null && (best < 0 || v > (values[best] as number))) best = i;
  });
  return best;
}
