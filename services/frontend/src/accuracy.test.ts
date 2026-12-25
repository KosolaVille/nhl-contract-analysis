import { describe, expect, it } from "vitest";
import { averageMoney, biggestMisses, errorByKind, errorBySize, miss, rangeHeld, roundMoney, side, summarize } from "./accuracy";
import type { TestedDeal } from "./api";

const deal = (id: number, paid: number, predicted: number, over: Partial<TestedDeal> = {}): TestedDeal => ({
  player_id: id, first_name: "A", last_name: `P${id}`, position: "C", current_team_abbrev: "TOR", headshot_url: null,
  contract_id: id, position_group: "F", fa_status: "UFA", signed: "2025-07-01", term: 4, cap_hit: String(paid * 1e6),
  paid: String(paid * 1e6), predicted: String(predicted * 1e6), predicted_term: 3,
  predicted_known_term: String(paid * 1e6), simple_guess: String((paid + 4) * 1e6), ...over,
});
const deals = [deal(1, 6, 4), deal(2, 3, 3.5), deal(3, 1, 4.5), deal(4, 9, 8.5, { position_group: "D", fa_status: "RFA" })];

describe("summarize", () => {
  it("averages the misses and compares them with the simple guess", () => {
    const s = summarize(deals)!;
    expect(s.error).toBeCloseTo(((2 + 0.5 + 3.5 + 0.5) / 4) * 1e6);
    expect(s.simpleError).toBeCloseTo(4e6);
    expect(s.better).toBeCloseTo(1 - 1.625 / 4);
    expect(s.closeShare).toBe(0.5);
    expect(s.lean).toBeCloseTo(-0.375e6); // the model said too much on average
    expect(s.termError).toBe(1);
    expect(s.knownTermError).toBe(0);
  });
  it("has nothing to say without deals", () => expect(summarize([])).toBeNull());
});

describe("misses", () => {
  it("knows which side a deal fell on", () => {
    expect(deals.map(side)).toEqual(["more", "close", "less", "close"]);
    expect(miss(deals[0])).toBe(2e6);
    expect(side(deal(9, 5, 4))).toBe("close"); // exactly a million
  });
  it("lists the largest first and leaves close ones out", () => {
    const more = [deal(5, 9, 6), ...deals];
    expect(biggestMisses(more, "more", 5).map((d) => d.player_id)).toEqual([5, 1]);
    expect(biggestMisses(more, "more", 1)).toHaveLength(1);
    expect(biggestMisses(more, "less", 5).map((d) => d.player_id)).toEqual([3]);
  });
});

describe("groups", () => {
  it("splits by what the model said and skips empty sizes", () => {
    expect(errorBySize(deals).map((g) => [g.label, g.n])).toEqual([["$2M to $5M", 3], ["$8M and up", 1]]);
  });
  it("splits by position and status", () => {
    const g = errorByKind(deals);
    expect(g.map((x) => [x.label, x.n])).toEqual([["Forwards, UFA", 3], ["Defensemen, RFA", 1]]);
    expect(g[1].share).toBeCloseTo(0.5 / 9);
  });
});

describe("rangeHeld", () => {
  const r = (n: number, within90: number, below90: number) => ({ player_type: "skater" as const, tested_season: 1, n, within50: 0.5, within90, below90 });
  it("weighs seasons by their players", () => {
    const got = rangeHeld([r(100, 0.8, 0.1), r(300, 1, 0)])!;
    expect(got.within).toBeCloseTo(0.95);
    expect(got.below).toBeCloseTo(0.025);
    expect(got.above).toBeCloseTo(0.025);
  });
  it("is null with no seasons", () => expect(rangeHeld([])).toBeNull());
});

it("formats averages and single deals", () => {
  expect(averageMoney(-1_049_000)).toBe("$1.05M");
  expect(roundMoney("6340000")).toBe("$6.3M");
});
