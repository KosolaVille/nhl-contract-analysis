import { describe, expect, it } from "vitest";
import type { BreakEvenYear, Category, PlayerValue, ViewValue } from "./api";
import { explainValue, type ViewId } from "./explain";

const VIEWS: ViewId[] = ["contract", "projection", "season", "to_date"];
const CATEGORIES: Category[] = ["Bargain", "Good value", "Fair", "Overpay", "Dead money"];

const year = (id: number, need: number, expected: number): BreakEvenYear => ({
  season_id: id, cap: "104000000", breakeven_gar: "20", expected_gar: "10",
  required: { points: need }, expected: { points: expected },
});

function viewOf(view: ViewValue["view"], over: Partial<ViewValue> = {}): ViewValue {
  return {
    view, cap_hit: "6000000", gar: "10", gar_low: "4", gar_high: "16", value: "5000000", value_low: "2600000",
    value_high: "7400000", surplus: "-1000000", category: "Fair", seasons: "3.00", toi_sec: null,
    factors: [["replacement", 9], ["playmaking", 3], ["finishing", -2]], ...over,
  };
}

function player(over: Partial<PlayerValue> = {}): PlayerValue {
  return {
    player_id: 1, season_id: 20262027, status: "valued", position_group: "F", contract_id: 1, signing_status: "UFA",
    cap_hit: "6000000", projected_gar: "10", gar_low: "4", gar_high: "16", value: "5000000", value_low: "2600000",
    value_high: "7400000", surplus: "-1000000", category: "Fair", market_estimate: null, rfa_saving: null,
    factors: [["replacement", 9], ["playmaking", 3], ["finishing", -2]], payback_season: null, success_pct: null,
    n_comparables: null, breakeven: [year(20262027, 50, 40), year(20272028, 46, 42)], built_at: null,
    realized_gar: null, realized_gar_raw: null, realized_toi_sec: null, season_progress: null, games_played: null,
    views: {}, ...over,
  };
}

const text = (v: PlayerValue, view?: ViewId) => explainValue(v, view).join(" ");

describe("explainValue: verdict", () => {
  const cases: [Category, string, string, RegExp][] = [
    ["Bargain", "11000000", "5000000", /great contract for the team.*worth about \$11M, \$5M more than his \$6M cap hit/],
    ["Good value", "8500000", "2500000", /good contract for the team.*worth about \$8.5M, \$2.5M more than his \$6M cap hit/],
    ["Fair", "6200000", "200000", /a fair contract\. .*worth about \$6.2M, close to his \$6M cap hit/],
    ["Overpay", "2500000", "-3500000", /bad contract for the team.*worth about \$2.5M, \$3.5M less than his \$6M cap hit/],
    ["Dead money", "850000", "-5150000", /very bad contract for the team.*level of a minimum-salary player, against a \$6M cap hit/],
  ];
  it.each(cases)("%s", (category, value, surplus, expected) => {
    expect(explainValue(player({ category, value, surplus }), "projection")[0]).toMatch(expected);
  });

  it("gives dead money its value when that is clearly above the minimum salary", () => {
    const v = player({ category: "Dead money", value: "1420000", surplus: "-4580000" });
    expect(explainValue(v, "projection")[0]).toContain("worth about $1.4M, $4.6M less than");
  });

  it("says which way a fair contract leans when the gap is real", () => {
    expect(text(player({ surplus: "-1500000" }), "projection")).toContain("a fair contract, leaning expensive");
    expect(text(player({ surplus: "1500000", value: "7500000" }), "projection")).toContain("a fair contract, leaning good");
  });
});

describe("explainValue: the picked view", () => {
  const v = player({
    category: "Fair",
    views: {
      contract: viewOf("contract", { category: "Bargain", value: "9000000", surplus: "3000000", value_low: "7000000", value_high: "11000000" }),
      season: viewOf("season", { category: "Overpay", value: "2000000", surplus: "-4000000", value_low: "900000", value_high: "3100000", seasons: "1.00" }),
      to_date: viewOf("to_date", { category: "Good value", value: "8000000", surplus: "2000000", value_low: "8000000", value_high: "8000000", seasons: "2.44" }),
    },
  });

  it("uses that view's own numbers", () => {
    expect(explainValue(v, "contract")[0]).toBe("This is a great contract for the team. Over the 3 seasons counted, his play is worth about $9M a season, $3M more than his $6M cap hit.");
    expect(explainValue(v, "projection")[0]).toMatch(/^For 2026-27, this is a fair contract/);
    expect(explainValue(v, "season")[0]).toMatch(/^On this season's play alone, this is a bad contract.*At this pace, .*\$2M/);
    expect(explainValue(v, "to_date")[0]).toMatch(/^So far this has been a good contract.*In the 2.4 seasons played, his play was worth about \$8M a season/);
  });

  it("falls back to the projection when the view has no data, as the page does", () => {
    expect(explainValue(player(), "season")).toEqual(explainValue(player(), "projection"));
  });
});

describe("explainValue: reasons", () => {
  it("names what lifts and what pulls down, the largest first, small ones left out", () => {
    const v = player({ factors: [["powerplay", 2], ["playmaking", 4], ["finishing", -3], ["puck", 0.2]] });
    expect(explainValue(v, "projection")[1]).toBe("His value comes mainly from passing and power-play work, while finishing pulls it down.");
  });

  it("scales the threshold for sums over several seasons", () => {
    const over = { seasons: "4.00", factors: [["playmaking", 9], ["finishing", -1]] as [string, number][] };
    expect(explainValue(player({ views: { to_date: viewOf("to_date", over) } }), "to_date")[1]).toBe("His value comes mainly from passing.");
  });

  it("starts from what holds back a player with no value", () => {
    const v = player({ category: "Dead money", projected_gar: "-3", factors: [["high_danger", -22], ["replacement", 8], ["low_danger", -12]], position_group: "G" });
    expect(explainValue(v, "projection")[1]).toBe("His work on the hardest shots and his work on easy shots pull him down most; a regular workload helps, but not enough.");
  });

  it("says that the whole-contract reasons are this season's", () => {
    expect(explainValue(player({ views: { contract: viewOf("contract") } }), "contract")[1]).toMatch(/^The 2026-27 forecast comes mainly from/);
  });

  it("skips the sentence when nothing stands out", () => {
    expect(explainValue(player({ factors: [["puck", 0.1]] }), "projection")).toHaveLength(3);
  });
});

describe("explainValue: how sure", () => {
  it("is clear when the whole range is on one side of the cap hit", () => {
    expect(text(player({ category: "Bargain", value_low: "7000000", value_high: "9000000" }), "projection")).toContain("even the low end of the likely (90%) range, $7M to $9M, is above his cap hit");
    expect(text(player({ category: "Overpay", value_low: "1000000", value_high: "5000000" }), "projection")).toContain("even the high end of the likely (90%) range, $1M to $5M, is below his cap hit");
  });
  it("is uncertain when the cap hit is inside the range", () => {
    expect(text(player(), "projection")).toContain("uncertain: the likely (90%) range, $2.6M to $7.4M, includes his cap hit");
  });
  it("explains why a clear gap can still be rated fair", () => {
    const below = text(player({ value_low: "850000", value_high: "3700000", value: "850000", surplus: "-5150000" }), "projection");
    expect(below).toContain("is all below his cap hit, but the gap is not among the widest at his position");
    expect(below).not.toContain("fairly clear");
    expect(text(player({ value_low: "6500000", value_high: "8500000" }), "projection")).toContain("too small to rate higher than fair");
  });
  it("does not print a range with one number twice", () => {
    expect(text(player({ category: "Overpay", value_low: "850000", value_high: "850000" }), "projection")).toContain("stays at about $850K");
  });
  it("gives no range for games already played", () => {
    expect(text(player({ views: { to_date: viewOf("to_date") } }), "to_date")).toContain("only at games already played");
  });
});

describe("explainValue: what it takes", () => {
  it("reads one season for the season views and the seasons left for the contract views", () => {
    const v = player({ views: { contract: viewOf("contract"), season: viewOf("season") } });
    expect(text(v, "projection")).toContain("this season, he needs the overall impact of a typical 50-point player; the forecast has him below that, at the level of 40 points");
    expect(text(v, "season")).toContain("typical 50-point player; his current pace has him below that, at the level of 40 points");
    expect(text(v, "contract")).toContain("Looking only at the 2 seasons left, this one included, to be worth his cap hit, he needs the overall impact of a typical 48-point player; the forecast has him below that, at the level of 41 points");
  });
  it("reads the season's own pace from the table's line, not the forecast", () => {
    // 10 goals = 40 points and 20 goals = 50 points, so a pace of 25 goals = 55.
    const v = player({ views: { season: viewOf("season", { gar: "25", category: "Good value", surplus: "2500000", value: "8500000" }) } });
    expect(text(v, "season")).toContain("above that, at the level of 55 points");
  });
  it("sets no target for a minimum deal, which no value can fall under", () => {
    const v = player({ value: "850000", surplus: "75000", cap_hit: "775000", breakeven: [year(20262027, 19, 14)] });
    expect(explainValue(v, "projection")).toHaveLength(3);
  });
  it("says so when he is above it or right there", () => {
    expect(text(player({ breakeven: [year(20262027, 30, 45)] }), "projection")).toContain("above that, at the level of 45 points");
    expect(text(player({ breakeven: [year(20262027, 45.2, 44.9)] }), "projection")).toContain("right where the forecast has him");
  });

  const goalie = (over: Partial<PlayerValue> = {}) =>
    player({ position_group: "G", breakeven: [], factors: [["replacement", 9], ["high_danger", 4], ["low_danger", -3]], ...over });

  it("counts goals saved for goalies, from the slope of the shown range", () => {
    // 6 goals up the range are worth $2.4M, so the missing $1M is 2.5 goals.
    expect(text(goalie(), "projection")).toMatch(/needs to save about [23] more goals than the forecast expects/);
    expect(text(goalie({ value: "8000000", surplus: "2000000", value_low: "5600000", value_high: "10400000" }), "projection")).toContain("could save about 5 fewer goals than the forecast expects");
    expect(text(goalie(), "projection")).toContain("a regular workload and his work on the hardest shots, while his work on easy shots pulls it down");
  });
  it("counts from zero for a goalie whose value sits at the minimum salary", () => {
    // Value stays at $1M until -4 reaches 0, then $0.5M a goal: 4 + 10 goals to $6M.
    const v = goalie({ projected_gar: "-4", gar_low: "-12", gar_high: "4", value: "1000000", value_low: "1000000", value_high: "3000000", surplus: "-5000000", category: "Dead money" });
    expect(text(v, "projection")).toContain("about 14 more goals");
  });
  it("counts from this season for a goalie, since played seasons cannot change", () => {
    const v = goalie({ views: { contract: viewOf("contract", { value: "1000000", surplus: "-5000000", seasons: "6.00" }) } });
    expect(text(v, "contract")).toMatch(/Looking only at this season, to be worth his cap hit, he needs to save about [23] more goals/);
  });
  it("leaves the sentence out when the range cannot give a slope", () => {
    const v = goalie({ projected_gar: "-9", gar_low: "-14", gar_high: "-1", value: "850000", value_low: "850000", value_high: "850000", surplus: "-5150000" });
    expect(explainValue(v, "projection")).toHaveLength(3);
  });
});

describe("explainValue: every category, view and position", () => {
  const surplus: Record<Category, number> = { Bargain: 5e6, "Good value": 2.5e6, Fair: 0, Overpay: -3e6, "Dead money": -5e6 };
  for (const category of CATEGORIES)
    for (const view of VIEWS)
      for (const position_group of ["F", "D", "G"] as const)
        it(`${category}, ${view}, ${position_group}`, () => {
          const n = { category, surplus: String(surplus[category]), value: String(6e6 + surplus[category]) };
          const v = player({
            position_group, ...n, breakeven: position_group === "G" ? [] : player().breakeven,
            views: { contract: viewOf("contract", n), season: viewOf("season", n), to_date: viewOf("to_date", n) },
          });
          const out = explainValue(v, view);
          expect(out.length).toBeGreaterThanOrEqual(2);
          expect(out.length).toBeLessThanOrEqual(4);
          expect(out.join(" ")).not.toMatch(/\bGAR\b|replacement|xG|NaN|undefined|Infinity/i);
        });

  it("says nothing without a value", () => {
    expect(explainValue(player({ status: "no_history" }))).toEqual([]);
  });
});

describe("explainValue: a defenceman's minutes", () => {
  // Under replacement in goals, but worth his minutes (2026-12-25).
  const v = player({
    position_group: "D", projected_gar: "-1.4", value: "5300000", surplus: "-700000",
    factors: [["role", 12.4], ["replacement", 4.9], ["penalties", -2.5], ["playmaking", -2.2]],
  });

  it("says that his value comes from them", () => {
    expect(text(v, "projection")).toContain("His value comes mainly from regular ice time and the minutes his coach trusts him with, while");
    expect(text(v, "projection")).not.toContain("not enough");
  });

  it("ties the point target to them", () => {
    expect(text(v, "projection")).toContain("a typical 50-point player in the minutes he plays;");
    expect(text(player(), "projection")).toContain("a typical 50-point player;");
  });
});
