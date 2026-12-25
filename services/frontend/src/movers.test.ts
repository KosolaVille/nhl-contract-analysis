import { describe, expect, it } from "vitest";
import type { Mover, Movers } from "./api";
import { coverage, why, workload } from "./movers";

const mover = (over: Partial<Mover> = {}): Mover => ({
  contract_id: 1, player_id: 1, first_name: "Test", last_name: "Player", position: "C", current_team_abbrev: "TOR",
  headshot_url: null, cap_hit: "3000000", value: "5000000", surplus: "2000000", category: "Fair", change: "400000",
  games: 3, team_games: 4, toi_per_game_sec: 1100, reasons: [["playmaking", 0.4], ["finishing", 0.2]], ...over,
});
const week = (over: Partial<Movers> = {}): Movers => ({
  season_id: 20262027, since: "2026-12-26T12:00:00Z", until: "2027-01-02T12:00:00Z", nights: 7, left_out: 0, risers: [], fallers: [], ...over,
});

describe("why", () => {
  it("names what moved, in the direction the value went", () => {
    expect(why(mover())).toBe("Up most in passing and finishing.");
    expect(why(mover({ change: "-400000", reasons: [["powerplay", -0.4]] }))).toBe("Down most in power-play work.");
  });
  it("says that he did not play instead of blaming his play", () => {
    expect(why(mover({ games: 0, change: "-1", reasons: [["ice_time", -0.2]] }))).toBe("Did not play on the days counted.");
    expect(why(mover({ games: 0, reasons: [["ice_time", 0.2]] }))).toBe("Up most in ice time.");
  });
  it("does not claim a missed game when the boxscores are missing", () => {
    expect(why(mover({ games: null, team_games: null }))).toMatch(/^Up most/);
    expect(why(mover({ reasons: [["unknown", 1]] }))).toBe("Small changes in many parts of his game.");
  });
});

describe("workload", () => {
  it("shows games and ice time", () => {
    expect(workload(mover())).toBe("3 games, 18:20 a game");
    expect(workload(mover({ games: 1, toi_per_game_sec: null }))).toBe("1 game");
    expect(workload(mover({ games: 0 }))).toBeNull();
  });
});

describe("coverage", () => {
  it("is honest about a short or broken week", () => {
    expect(coverage(week())).toBe("Dec 26 to Jan 2.");
    expect(coverage(week({ until: "2026-12-28T12:00:00Z", nights: 2 }))).toBe("Dec 26 to Dec 28: 2 days of games so far, not yet a whole week.");
    expect(coverage(week({ left_out: 1, nights: 6 }))).toContain("One update was left out");
    expect(coverage(week({ until: "2026-12-26T18:00:00Z", nights: 0 }))).toBe("Dec 26 to Dec 26: no new games yet.");
    expect(coverage(week({ since: null }))).toBe("");
  });
});
