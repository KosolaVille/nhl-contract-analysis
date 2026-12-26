import { describe, expect, it } from "vitest";
import type { CapOutlookPlayer, ContractValueRow } from "./api";
import { barsOf, byCapHit, shortName, timelineLength } from "./contractTimeline";

const FIRST = 20262027;
const p = (cap_hits: (string | null)[], end_season: number) => ({ player_id: 1, cap_hits, end_season }) as CapOutlookPlayer;
const value = (cap_hit: string, end_season: number) => ({ cap_hit, end_season, category: "Bargain" }) as ContractValueRow;

describe("barsOf", () => {
  it("runs a deal on past the seasons with known cap hits", () => {
    expect(barsOf(p(["14", "14", "14"], 20322033), FIRST, 8, value("14.00", 20322033))).toEqual([
      { from: 0, to: 6, capHit: 14, category: "Bargain", goesOn: false },
    ]);
  });

  it("draws an extension as its own bar without a rating", () => {
    expect(barsOf(p(["6", "10", "10"], 20312032), FIRST, 8, value("6", 20262027))).toEqual([
      { from: 0, to: 0, capHit: 6, category: "Bargain", goesOn: false },
      { from: 1, to: 5, capHit: 10, category: null, goesOn: false },
    ]);
  });

  it("does not rate an extension at the same price", () => {
    expect(barsOf(p(["3", "3", "3"], 20282029), FIRST, 5, value("3", 20262027)).map((b) => [b.from, b.to, b.category])).toEqual([[0, 0, "Bargain"], [1, 2, null]]);
  });

  it("leaves a deal unrated when the rating is for another price", () => {
    expect(barsOf(p(["3"], FIRST), FIRST, 5, value("4", FIRST))[0].category).toBeNull();
  });

  it("starts later when nothing is paid this season", () => {
    expect(barsOf(p([null, "3", null], 20272028), FIRST, 5, undefined)).toEqual([{ from: 1, to: 1, capHit: 3, category: null, goesOn: false }]);
  });

  it("says when a deal goes on past the last column", () => {
    expect(barsOf(p(["8", "8", "8"], 20352036), FIRST, 8, undefined)).toEqual([{ from: 0, to: 7, capHit: 8, category: null, goesOn: true }]);
  });
});

it("is as long as the longest deal, within what is known and eight seasons", () => {
  expect(timelineLength([p([], 20272028)], FIRST, 5)).toBe(5);
  expect(timelineLength([p([], 20322033)], FIRST, 5)).toBe(7);
  expect(timelineLength([p([], 20402041)], FIRST, 5)).toBe(8);
});

it("adds an initial only when two share a last name", () => {
  const team = [["Jack", "Hughes"], ["Luke", "Hughes"], ["Nico", "Hischier"]].map(([first_name, last_name]) => ({ first_name, last_name }) as CapOutlookPlayer);
  expect(team.map((x) => shortName(x, team))).toEqual(["J. Hughes", "L. Hughes", "Hischier"]);
  const twins = ["C", "D"].map((position) => ({ first_name: "Elias", last_name: "Pettersson", position }) as CapOutlookPlayer);
  expect(twins.map((x) => shortName(x, twins))).toEqual(["E. Pettersson (C)", "E. Pettersson (D)"]);
});

it("puts the biggest cap hit first, a coming extension included", () => {
  expect(byCapHit([p(["900000"], FIRST), p(["950000", "13000000"], 20272028), p(["7000000"], FIRST)]).map((x) => x.cap_hits)).toEqual([
    ["950000", "13000000"], ["7000000"], ["900000"],
  ]);
});
