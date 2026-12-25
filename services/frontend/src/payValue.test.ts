import { describe, expect, it } from "vitest";
import type { ContractValueRow } from "./api";
import { countAbove, isHighlighted, layoutLabels, moneyAxis, nearestDot, placeDots } from "./payValue";

const row = (id: number, cap: number, value: number, over: Partial<ContractValueRow> = {}): ContractValueRow => ({
  contract_id: id, player_id: id, first_name: "A", last_name: `Player${id}`, position: "C", position_group: "F",
  team_abbrev: "MIN", headshot_url: null, signing_status: "UFA", start_season: 20262027, length_years: 1,
  end_season: 20262027, cap_hit: String(cap), value: String(value), value_low: "0", value_high: "0",
  surplus: String(value - cap), category: "Fair", projected_gar: "0", extension: null, ...over,
});
const box = { left: 40, top: 10, width: 400, height: 300 };
const none = { position: "", team: "", category: "", status: "" };

describe("moneyAxis", () => {
  it("starts at zero and ends past the largest value", () => {
    const a = moneyAxis(18e6);
    expect(a.ticks).toEqual([0, 5e6, 10e6, 15e6]);
    expect(a.hi).toBeGreaterThan(18e6);
  });
  it("has a usable range with no data", () => {
    expect(moneyAxis(0)).toEqual({ hi: 5e6, ticks: [0, 5e6] });
  });
});

describe("placeDots", () => {
  it("puts pay = value on the break-even line, whatever the axis lengths", () => {
    const [a, b] = placeDots([row(1, 5e6, 5e6), row(2, 10e6, 10e6)], box, 20e6, 25e6);
    const x0 = box.left;
    const y0 = box.top + box.height;
    expect((y0 - a.y) / (a.x - x0)).toBeCloseTo((y0 - b.y) / (b.x - x0));
  });
  it("puts a bargain above the line and an overpay below it", () => {
    const [even, good, bad] = placeDots([row(1, 5e6, 5e6), row(2, 5e6, 9e6), row(3, 5e6, 1e6)], box, 20e6, 20e6);
    expect(good.y).toBeLessThan(even.y);
    expect(bad.y).toBeGreaterThan(even.y);
  });
});

describe("isHighlighted", () => {
  it("matches every chosen filter and everything when none is chosen", () => {
    const r = row(1, 1, 1, { position_group: "D", team_abbrev: "COL" });
    expect(isHighlighted(r, none)).toBe(true);
    expect(isHighlighted(r, { ...none, team: "COL", position: "D" })).toBe(true);
    expect(isHighlighted(r, { ...none, team: "COL", position: "F" })).toBe(false);
    expect(isHighlighted(r, { ...none, category: "Bargain" })).toBe(false);
    expect(isHighlighted(r, { ...none, status: "RFA" })).toBe(false);
  });
});

describe("nearestDot", () => {
  const dots = placeDots([row(1, 5e6, 5e6), row(2, 6e6, 5e6)], box, 20e6, 20e6);
  it("picks the closest dot within reach", () => {
    expect(nearestDot(dots, dots[1].x + 3, dots[1].y, 24)?.row.contract_id).toBe(2);
  });
  it("returns null when nothing is near", () => {
    expect(nearestDot(dots, dots[0].x, dots[0].y - 100, 24)).toBeNull();
  });
});

describe("layoutLabels", () => {
  it("adds the initial when two players share a last name", () => {
    const dots = placeDots([row(1, 5e6, 15e6, { last_name: "Hughes", first_name: "Quinn" }), row(2, 15e6, 5e6, { last_name: "Hughes", first_name: "Jack" })], box, 20e6, 20e6);
    expect(layoutLabels(dots, box, 2, 4).map((l) => l.text)).toEqual(["Q. Hughes", "J. Hughes"]);
  });
  it("names the best and the worst first and respects the limit", () => {
    const dots = placeDots([row(1, 5e6, 5.5e6), row(2, 5e6, 15e6), row(3, 12e6, 2e6)], box, 20e6, 20e6);
    expect(layoutLabels(dots, box, 2, 4).map((l) => l.id).sort()).toEqual([2, 3]);
  });
  it("never covers another dot: moves the name to a free side", () => {
    const dots = placeDots([row(1, 10e6, 18e6), row(2, 11e6, 18e6)], box, 20e6, 20e6);
    expect(layoutLabels(dots, box, 1, 4)[0]).toMatchObject({ id: 1, anchor: "end" });
  });
  it("leaves out a name with no free side", () => {
    const crowd = Array.from({ length: 49 }, (_, i) => row(i, 9e6 + (i % 7) * 0.4e6, 9e6 + Math.floor(i / 7) * 0.4e6));
    const labels = layoutLabels(placeDots(crowd, box, 20e6, 20e6), box, 49, 4);
    expect(labels.some((l) => l.id === 24)).toBe(false); // the middle of the crowd
  });
});

it("countAbove counts contracts worth more than they cost", () => {
  expect(countAbove([row(1, 1, 2), row(2, 2, 2), row(3, 3, 2)])).toBe(1);
});
