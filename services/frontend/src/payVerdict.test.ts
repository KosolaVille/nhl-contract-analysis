import { describe, expect, it } from "vitest";
import type { PlayerValue } from "./api";
import { heroNumbers, payVerdict } from "./payVerdict";

describe("payVerdict", () => {
  it("says which way the gap goes", () => {
    expect(payVerdict(9_250_000)).toBe("Paid $9.3M less than he is worth");
    expect(payVerdict(-5_936_000)).toBe("Paid $5.9M more than he is worth");
    expect(payVerdict(640_000)).toBe("Paid $640K less than he is worth");
  });

  it("calls only a small gap about the same", () => {
    expect(payVerdict(-120_000)).toBe("Paid about what he is worth");
    expect(payVerdict(-3_500_000)).toBe("Paid $3.5M more than he is worth");
  });
});

describe("heroNumbers", () => {
  const v = {
    status: "valued", season_id: 20262027, cap_hit: "9000000", value: "8000000", surplus: "-1000000", category: "Fair",
    views: { contract: { cap_hit: "9000000", value: "12000000", surplus: "3000000", category: "Good value", seasons: "5" } },
  } as unknown as PlayerValue;

  it("shows the picked view", () => {
    expect(heroNumbers(v, "contract", null)).toEqual({
      paid: 9e6, worth: 12e6, surplus: 3e6, category: "Good value", period: "Per season over the whole contract, 5 seasons",
    });
  });

  it("falls back to the projection, labelled as such", () => {
    const projection = { paid: 9e6, worth: 8e6, surplus: -1e6, category: "Fair", period: "2026-27 projection" };
    expect(heroNumbers(v, "projection", null)).toEqual(projection);
    expect(heroNumbers(v, "season", null)).toEqual(projection);
  });

  it("shows the pay and says why there is no value", () => {
    const none = { status: "no_history", season_id: null, cap_hit: null, value: null, surplus: null, category: null, views: {} } as unknown as PlayerValue;
    expect(heroNumbers(none, "contract", "950000")).toEqual({
      paid: 950_000, worth: null, surplus: null, category: null, period: "Too few NHL games to value yet",
    });
  });
});
