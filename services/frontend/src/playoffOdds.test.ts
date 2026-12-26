import { describe, expect, it } from "vitest";
import type { OutlookSkater, SeasonOutlook } from "./api";
import { effectText, finish, goalieShares, lineupAfter, notCounted, notPlaying, percent, playoffChances, shift, tradeEffect } from "./playoffOdds";
import saved from "./testdata/season.json";

const data = saved as unknown as SeasonOutlook & { expected: number[] };
const [a, b] = [data.teams[0], data.teams[7]];
const star = 1000; // the best forward of team 0
const depth = 8011; // the last forward in team 7's lineup

describe("playoffChances", () => {
  it("agrees with the Python version on the same season", () => {
    const got = playoffChances(data, [], 20000);
    got.forEach((p, i) => expect(Math.abs(p - data.expected[i])).toBeLessThan(0.02));
    expect(got.reduce((s, p) => s + p, 0)).toBeCloseTo(16, 6);
  });
  it("gives the same answer every time", () => {
    expect(playoffChances(data, [], 200)).toEqual(playoffChances(data, [], 200));
  });
  it("a stronger team makes it more often", () => {
    const shifts = data.teams.map((_, i) => (i === 0 ? 0.3 : 0));
    expect(playoffChances(data, shifts, 2000)[0]).toBeGreaterThan(playoffChances(data, [], 2000)[0]);
  });
});

describe("lineupAfter", () => {
  it("keeps twelve forwards and six defencemen", () => {
    const count = (men: OutlookSkater[]) => [men.filter((p) => p.position === "F").length, men.filter((p) => p.position === "D").length];
    expect(count(lineupAfter(a, new Set([star]), []))).toEqual([12, 6]);
    expect(count(lineupAfter(a, new Set(), b.skaters.slice(0, 3)))).toEqual([12, 6]);
  });
  it("fills an empty place with a call-up, not with a scratched man", () => {
    const men = lineupAfter(a, new Set([star]), []);
    expect(men.some((p) => p.player_id === 0 && p.gar60 === 0)).toBe(true);
    expect(men.some((p) => p.player_id === 1012)).toBe(false);
  });
  it("leaves out a new man who usually plays less than everyone here", () => {
    const rookie: OutlookSkater = { player_id: 9, position: "F", seconds: 300, gar60: 1, plays: true };
    expect(lineupAfter(a, new Set(), [rookie]).some((p) => p.player_id === 9)).toBe(false);
  });
});

describe("shift", () => {
  it("is zero for a trade of picks", () => {
    expect(shift(a, [], [], data)).toEqual({ mid: 0, sd: 0 });
  });
  it("losing the star hurts and getting him helps", () => {
    expect(shift(a, [star], [depth], data).mid).toBeLessThan(0);
    expect(shift(b, [depth], [star], data).mid).toBeGreaterThan(0);
  });
  it("does not count a man twice who is on the new team already", () => {
    expect(shift(a, [], [star], data)).toEqual({ mid: 0, sd: 0 });
  });
  it("losing every goalie does not help", () => {
    expect(shift(a, a.goalies.map((g) => g.player_id), [], data).mid).toBeLessThan(0);
  });
  it("counts a goalie by his share of the games", () => {
    expect([...goalieShares(a.goalies).values()]).toEqual([0.7, 0.3]);
    // 1050 (rate .05, 7 starts) goes to a team whose starter has 7 too: half the games each
    const got = shift(b, [], [1050], data);
    expect(got.mid).toBeCloseTo(0.796 * (0.5 * 0.05 + 0.5 * -0.03 - (0.7 * -0.03 + 0.3 * -0.02)), 6);
  });
});

describe("tradeEffect", () => {
  it("shows a range around the change", () => {
    const [x, y] = finish(tradeEffect(data, [a.team, b.team], [[star], [depth]], 2000))!;
    expect(x.after).toBeLessThan(x.before);
    expect(y.after).toBeGreaterThan(y.before);
    for (const e of [x, y]) {
      expect(e.low).toBeLessThan(e.after - e.before);
      expect(e.high).toBeGreaterThan(e.after - e.before);
    }
  });
  it("does not move for picks, and is null without the team", () => {
    const [x] = finish(tradeEffect(data, [a.team, b.team], [[], []], 200))!;
    expect([x.after - x.before, x.low, x.high]).toEqual([0, 0, 0]);
    expect(finish(tradeEffect(data, ["XXX", b.team], [[], []], 200))).toBeNull();
  });
  it("names players it does not know", () => {
    expect(notCounted(data, [star, 5])).toEqual([5]);
  });
  it("names skaters who did not play last time", () => {
    expect(notPlaying(data, [star, 1012])).toEqual([1012]);
  });
});

describe("texts", () => {
  it("says the change and its range", () => {
    expect(effectText({ before: 0.54, after: 0.6, low: 0.01, high: 0.11 })).toBe("+6 percentage points, likely between +1 and +11");
    expect(effectText({ before: 0.06, after: 0.05, low: -0.03, high: 0 })).toBe("−1 percentage point, likely between −3 and 0");
    expect(effectText({ before: 0.5, after: 0.502, low: -0.001, high: 0.004 })).toBe("Less than 1 percentage point");
    expect(effectText({ before: 0.5, after: 0.5, low: 0, high: 0 })).toBe("No change");
  });
  it("says the change between the percents shown", () => {
    expect(effectText({ before: 0.056, after: 0.074, low: -0.02, high: 0.06 })).toBe("+1 percentage point, likely between −2 and +6");
    expect(effectText({ before: 0.056, after: 0.064, low: 0, high: 0.02 })).toBe("Less than 1 percentage point, likely between 0 and +2");
    expect(effectText({ before: 0.0649, after: 0.0651, low: -0.01, high: 0.01 })).toBe("+1 percentage point, likely between −1 and +1");
    expect(effectText({ before: 0.98, after: 0.999, low: 0.01, high: 0.03 })).toBe("+2 percentage points, likely between +1 and +3");
  });
  it("is never quite certain", () => {
    expect([percent(0), percent(1), percent(0.426)]).toEqual(["under 1%", "over 99%", "43%"]);
  });
});
