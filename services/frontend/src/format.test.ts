import { describe, expect, it } from "vitest";
import { age, categoryClass, factorLabel, money, pct, season, signedMoney, toi } from "./format";

describe("format", () => {
  it("money", () => {
    expect(money("17000000")).toBe("$17M");
    expect(money(7575000)).toBe("$7.575M");
    expect(money(850000)).toBe("$850K");
    expect(money(null)).toBe("–");
  });
  it("season", () => expect(season(20262027)).toBe("2026-27"));
  it("toi", () => expect(toi("1044.9")).toBe("17:25"));
  it("pct", () => expect(pct("0.5234")).toBe("52.3%"));
  it("age", () => expect(age("1997-04-26", new Date("2026-12-09"))).toBe(29));
});


describe("value helpers", () => {
  it("signs surplus", () => {
    expect(signedMoney(4_200_000)).toBe("+$4.2M");
    expect(signedMoney("-1100000")).toBe("−$1.1M");
    expect(signedMoney(0)).toBe("$0");
    expect(signedMoney(null)).toBe("–");
  });
  it("labels factors and categories", () => {
    expect(factorLabel("ev_offense")).toBe("Even-strength offense");
    expect(factorLabel("new_thing")).toBe("new thing");
    expect(categoryClass("Dead money")).toBe("cat-dead");
  });
});
