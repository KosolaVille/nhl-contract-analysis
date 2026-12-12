import { describe, expect, it } from "vitest";
import { niceScale, peakIndex, yOf } from "./seasonChart";

describe("niceScale", () => {
  it("anchors at zero and rounds the top up to a round step", () => {
    expect(niceScale(0, 87)).toEqual({ lo: 0, hi: 100, ticks: [0, 25, 50, 75, 100] });
  });
  it("reaches below zero for negative values", () => {
    const s = niceScale(-3.2, 14.5);
    expect(s.lo).toBe(-5);
    expect(s.hi).toBe(15);
    expect(s.ticks).toContain(0);
  });
  it("has a non-empty range for all-zero data", () => {
    const s = niceScale(0, 0);
    expect(s.hi).toBeGreaterThan(s.lo);
  });
});

describe("yOf", () => {
  it("puts the top of the scale at the top and zero lower down", () => {
    const s = niceScale(-10, 30);
    expect(yOf(s.hi, s, 10, 100)).toBe(10);
    expect(yOf(s.lo, s, 10, 100)).toBe(110);
    expect(yOf(0, s, 10, 100)).toBe(10 + 75);
  });
});

describe("peakIndex", () => {
  it("finds the first largest value and skips nulls", () => {
    expect(peakIndex([3, null, 9, 9, 1])).toBe(2);
    expect(peakIndex([null, null])).toBe(-1);
  });
});
