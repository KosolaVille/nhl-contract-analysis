import { describe, expect, it } from "vitest";
import type { PlayerValue } from "./api";
import { playerViews } from "./views";

const v = (views: object, status = "valued") => ({ status, views }) as PlayerValue;

describe("playerViews", () => {
  it("opens on the whole contract, or on the asked period", () => {
    expect(playerViews(v({ contract: {}, season: {} }), null)).toEqual({ views: ["contract", "projection", "season"], view: "contract" });
    expect(playerViews(v({ contract: {}, season: {} }), "season").view).toBe("season");
    expect(playerViews(v({ contract: {} }), "nonsense").view).toBe("contract");
  });

  it("falls back to the projection when the period has no numbers", () => {
    expect(playerViews(v({ contract: {} }), "season")).toEqual({ views: ["contract", "projection"], view: "projection" });
  });

  it("offers nothing without a value", () => {
    expect(playerViews(v({}, "goalie"), null).views).toEqual([]);
    expect(playerViews(undefined, null).views).toEqual([]);
  });
});
