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

describe("a range cut at the salary limits", () => {
  it("piles up at the lowest salary and counts like the model, not like the shorter side", () => {
    // Estimate 2M with a spread of 3M, cut at 0.85M: a 1.5M cap hit is covered 57% of the time.
    const v = twentyValues(2 * M, 0.85 * M, 2 * M + 1.645 * 3 * M);
    expect(Math.min(...v)).toBe(0.85 * M);
    expect(v.filter((x) => x >= 1.5 * M)).toHaveLength(11);
  });

  it("piles up at the highest salary", () => {
    const v = twentyValues(19 * M, 19 * M - 1.645 * 4 * M, 20.8 * M);
    expect(Math.max(...v)).toBe(20.8 * M);
    expect(v.filter((x) => x >= 19.5 * M)).toHaveLength(9);
  });

  it("does not take rounding for a cut", () => {
    expect(Math.min(...twentyValues(10 * M, 5 * M + 1, 15 * M))).toBeLessThan(5 * M);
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

  it("draws nothing when the estimate is held at the minimum salary", () => {
    expect(puckChart(0.85 * M, 0.85 * M, 2 * M, 1 * M)).toBeNull();
  });

  it("says the count is a lower limit when the estimate is held at the highest salary", () => {
    expect(puckChart(21.75 * M, 13.4 * M, 21.75 * M, 12.5 * M)).toMatchObject({ covers: 19, atLeast: true });
    expect(puckChart(9.8 * M, 3.1 * M, 16.5 * M, 15 * M)?.atLeast).toBe(false);
  });
});
