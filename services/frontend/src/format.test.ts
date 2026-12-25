import { describe, expect, it } from "vitest";
import { age, categoryClass, factorLabel, money, pct, season, moneyShort, signedMoney, signedMoneyShort, surplusBarWidth, toi } from "./format";

describe("format", () => {
  it("money", () => {
    expect(money("17000000")).toBe("$17M");
    expect(money(7575000)).toBe("$7.575M");
    expect(money(850000)).toBe("$850K");
    expect(money(null)).toBe("–");
  });
  it("moneyShort", () => {
    expect(moneyShort("22134000")).toBe("$22.1M");
    expect(moneyShort(850000)).toBe("$850K");
    expect(moneyShort(null)).toBe("–");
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

describe("surplusBarWidth", () => {
  it("is empty at zero and for bad input", () => {
    expect(surplusBarWidth(0)).toBe(0);
    expect(surplusBarWidth(Number.NaN)).toBe(0);
  });
  it("scales with size, shows a sliver for small values and caps at 100", () => {
    expect(surplusBarWidth(5_000_000)).toBe(50);
    expect(surplusBarWidth(-5_000_000)).toBe(50);
    expect(surplusBarWidth(10_000)).toBe(4);
    expect(surplusBarWidth(25_000_000)).toBe(100);
  });
});

describe("signedMoneyShort", () => {
  it("rounds to one decimal of a million with a sign", () => {
    expect(signedMoneyShort(10_502_000)).toBe("+$10.5M");
    expect(signedMoneyShort(-3_997_000)).toBe("−$4M");
    expect(signedMoneyShort(-950_000)).toBe("−$950K");
    expect(signedMoneyShort(0)).toBe("$0");
    expect(signedMoneyShort(null)).toBe("–");
    expect(signedMoneyShort(999_600)).toBe("+$1M"); // not "+$1000K"
  });
});
