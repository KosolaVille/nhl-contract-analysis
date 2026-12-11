import { describe, expect, it } from "vitest";
import type { CardStats, PlayerCard } from "./api";
import { barsFor, compareRows, frontStats, leaderOf, parseIds, rarity, sortCards, stripHtml, svPct } from "./cards";

const stats = (s: Partial<CardStats> = {}): CardStats => ({
  games_played: null, goals: null, assists: null, points: null, plus_minus: null, toi_per_game_sec: null,
  points_per_60: null, wins: null, shutouts: null, save_pct: null, goals_against_avg: null, ...s,
});

function card(id: number, over: Partial<PlayerCard> = {}): PlayerCard {
  return {
    player_id: id, first_name: "Test", last_name: `P${id}`, position: "C", current_team_abbrev: "TOR",
    birth_date: null, headshot_url: null, sweater_number: id, season_id: 20262027,
    season: stats(), career: stats(), cap_hit: null, end_season: null, signing_status: null,
    expiry_status: null, value: null, surplus: null, category: null, ...over,
  };
}

describe("rarity", () => {
  it("follows the model's category", () => {
    expect(rarity("Bargain")).toBe("holo");
    expect(rarity("Dead money")).toBe("faded");
    expect(rarity(null)).toBe("plain");
  });
});

describe("frontStats", () => {
  it("shows points for skaters and save numbers for goalies", () => {
    expect(frontStats(card(1, { season: stats({ games_played: 30, goals: 12, assists: 20, points: 32 }) }))).toEqual([
      ["GP", "30"], ["G", "12"], ["A", "20"], ["P", "32"],
    ]);
    const g = card(2, { position: "G", season: stats({ games_played: 20, wins: 12, save_pct: "0.9154", goals_against_avg: "2.41" }) });
    expect(frontStats(g)).toEqual([["GP", "20"], ["W", "12"], ["SV%", ".915"], ["GAA", "2.41"]]);
    expect(frontStats(card(3))[0]).toEqual(["GP", "–"]);
  });
  it("writes save percentage hockey style", () => expect(svPct(0.9)).toBe(".900"));
});

describe("parseIds", () => {
  it("keeps distinct positive ids up to the limit", () => {
    expect(parseIds("8478402,abc,8478402,-1,8471214,8477934,8475166")).toEqual([8478402, 8471214, 8477934]);
    expect(parseIds(null)).toEqual([]);
  });
});

describe("leaderOf and barsFor", () => {
  it("marks one leader, none on a tie or with a single value", () => {
    expect(leaderOf([10, 30, 20], "high")).toBe(1);
    expect(leaderOf([2.4, 2.1, null], "low")).toBe(1);
    expect(leaderOf([5, 5], "high")).toBeNull();
    expect(leaderOf([5, null], "high")).toBeNull();
  });
  it("scales bars to the largest absolute value", () => {
    expect(barsFor([50, 100, null])).toEqual([50, 100, 0]);
    expect(barsFor([0, 0])).toEqual([0, 0]);
    expect(barsFor([2, 4, null], "low")).toEqual([100, 50, 0]);
  });
});

describe("compareRows", () => {
  const a = card(1, { season: stats({ games_played: 30, goals: 10, points: 30 }), career: stats({ games_played: 500, goals: 200, points: 450 }), cap_hit: "9000000", surplus: "-1000000", value: "8000000" });
  const b = card(2, { season: stats({ games_played: 28, goals: 15, points: 25 }), career: stats({ games_played: 100, goals: 30, points: 70 }), cap_hit: "1000000", surplus: "3000000", value: "4000000" });

  it("compares the chosen scope and marks the leaders", () => {
    const rows = compareRows([a, b], "season");
    const goals = rows.find((r) => r.label === "Goals")!;
    expect(goals.values).toEqual(["10", "15"]);
    expect(goals.leader).toBe(1);
    expect(rows.find((r) => r.label === "Points")!.leader).toBe(0);
    expect(compareRows([a, b], "career").find((r) => r.label === "Goals")!.values).toEqual(["200", "30"]);
  });
  it("never crowns a cap hit, but does the surplus", () => {
    const rows = compareRows([a, b], "season");
    expect(rows.find((r) => r.label === "Cap hit")!.leader).toBeNull();
    expect(rows.find((r) => r.label === "Surplus")!.values).toEqual(["−$1M", "+$3M"]);
    expect(rows.find((r) => r.label === "Surplus")!.leader).toBe(1);
  });
  it("drops stat rows nobody has and uses goalie rows for goalies", () => {
    expect(compareRows([a, b], "season").some((r) => r.label === "+/-")).toBe(false);
    const g = card(3, { position: "G", season: stats({ goals_against_avg: "2.5", games_played: 10 }) });
    const h = card(4, { position: "G", season: stats({ goals_against_avg: "2.1", games_played: 12 }) });
    const rows = compareRows([g, h], "season");
    expect(rows.find((r) => r.label === "GAA")!.leader).toBe(1);
    expect(rows.some((r) => r.label === "Points")).toBe(false);
  });
});

describe("sortCards", () => {
  it("sorts by surplus, cap hit, name or number", () => {
    const cs = [card(1, { last_name: "B", surplus: "1", cap_hit: "5" }), card(2, { last_name: "A", surplus: "3", cap_hit: null }), card(3, { last_name: "C", surplus: null, cap_hit: "9" })];
    expect(sortCards(cs, "value").map((c) => c.player_id)).toEqual([2, 1, 3]);
    expect(sortCards(cs, "cap").map((c) => c.player_id)).toEqual([3, 1, 2]);
    expect(sortCards(cs, "name").map((c) => c.last_name)).toEqual(["A", "B", "C"]);
    expect(sortCards(cs, "points")).toEqual(cs);
  });
});

describe("stripHtml", () => {
  it("leaves the photographer's name", () => {
    expect(stripHtml('<a href="//commons.wikimedia.org/wiki/User:X">Jane &amp; Co</a>\n')).toBe("Jane & Co");
  });
});
