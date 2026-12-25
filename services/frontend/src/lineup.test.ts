import { describe, expect, it } from "vitest";
import type { LineupUnit } from "./api";
import { gameDay, gameResult, linesNote, sharedNames, unitNote } from "./lineup";

const unit = (sec: string | null, xg: string | null): LineupUnit => ({ players: [], games_together: 1, toi_together_sec: sec, xgoals_pct: xg });

describe("unitNote", () => {
  it("gives the share of expected goals only after enough time together", () => {
    expect(unitNote(unit("12720.0", "0.5400"))).toBe("212 min together · 54% xG");
    expect(unitNote(unit("720.0", "0.9000"))).toBe("12 min together");
    expect(unitNote(unit(null, null))).toBeNull();
  });
});

describe("gameResult", () => {
  const game = { game_id: 1, game_date: "2026-12-22", home_team: "BOS", away_team: "TOR", home_score: 4, away_score: 3, last_period_type: "OT" };
  it("tells the game from the team's side", () => {
    expect(gameResult(game, "TOR")).toBe("Lost 3–4 at BOS (OT)");
    expect(gameResult(game, "BOS")).toBe("Won 4–3 vs TOR (OT)");
    expect(gameResult({ ...game, last_period_type: "REG" }, "BOS")).toBe("Won 4–3 vs TOR");
    expect(gameResult({ ...game, home_score: null }, "BOS")).toBe("vs TOR");
  });
});

it("keeps the game's date in every time zone", () => expect(gameDay("2026-12-22")).toBe("Dec 22"));

it("says when the lines are not from this game's shifts", () => {
  expect(linesNote("shifts")).toBeNull();
  expect(linesNote("earlier_games")).toMatch(/estimated from the team's earlier games/);
  expect(linesNote("ice_time")).toMatch(/only a guess/);
});

it("finds the last names that need an initial", () => {
  expect([...sharedNames([{ last_name: "Foligno" }, { last_name: "Boldy" }, { last_name: "Foligno" }])]).toEqual(["Foligno"]);
});
