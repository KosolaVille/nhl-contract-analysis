import { describe, expect, it } from "vitest";
import { puckChart, twentyValues } from "./twentyPucks";

const M = 1_000_000;

describe("twentyValues", () => {
  it("puts ten on each side of the estimate and one in twenty past each end of the 90% range", () => {
    const v = twentyValues(10 * M, 5 * M, 15 * M);
    expect(v).toHaveLength(20);
    expect(v).toEqual([...v].sort((a, b) => a - b));
    expect(v.filter((x) => x < 10 * M)).toHaveLength(10);
    expect([v.filter((x) => x < 5 * M).length, v.filter((x) => x > 15 * M).length]).toEqual([1, 1]);
  });

  it("stops at the highest salary when the estimate is there already", () => {
    expect(Math.max(...twentyValues(21.75 * M, 13.4 * M, 21.75 * M))).toBe(21.75 * M);
  });
});

describe("puckChart", () => {
  it("counts the answers that cover the cap hit", () => {
    expect(puckChart(9.8 * M, 3.1 * M, 16.5 * M, 15 * M)?.covers).toBe(2);
    expect(puckChart(18 * M, 12 * M, 21 * M, 8.85 * M)?.covers).toBe(20);
    expect(puckChart(2 * M, 1 * M, 3 * M, 9 * M)?.covers).toBe(0);
  });

  it("splits the columns at the cap hit, so the colours match the count", () => {
    for (const cap of [1, 7.77, 9.8, 15, 30]) {
      const c = puckChart(9.8 * M, 3.1 * M, 16.5 * M, cap * M)!;
      const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);
      expect(sum(c.columns)).toBe(20);
      expect(sum(c.columns.slice(c.capColumn))).toBe(c.covers);
      expect(c.start + c.capColumn * c.step).toBeCloseTo(cap * M, 0);
      expect(c.columns.length).toBeLessThanOrEqual(24);
      expect(c.capColumn).toBeGreaterThan(0);
    }
  });

  it("draws nothing when there is no spread", () => {
    expect(puckChart(8 * M, 8 * M, 8 * M, 6 * M)).toBeNull();
  });
});
