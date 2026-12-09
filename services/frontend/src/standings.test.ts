import { describe, expect, it } from "vitest";
import type { Standing } from "./api";
import { ordinal, withDivisionRanks } from "./standings";
import { accentColor } from "./data/teamInfo";
import { teamPositions } from "./data/mapData";
import teams from "./data/teams.json";

const row = (team_abbrev: string, division: string, points: number, games_played = 30, gf = 90, ga = 90): Standing => ({
  team_abbrev, name: team_abbrev, conference: null, division, games_played,
  wins: null, losses: null, ot_losses: null, points, goals_for: gf, goals_against: ga,
});

describe("withDivisionRanks", () => {
  it("ranks within each division by points, then games played", () => {
    const ranks = withDivisionRanks([
      row("MIN", "Central", 40), row("DAL", "Central", 44), row("COL", "Central", 40, 28),
      row("BOS", "Atlantic", 30),
    ]);
    expect(ranks.get("DAL")?.divisionRank).toBe(1);
    expect(ranks.get("COL")?.divisionRank).toBe(2);
    expect(ranks.get("MIN")?.divisionRank).toBe(3);
    expect(ranks.get("BOS")?.divisionRank).toBe(1);
  });
});

describe("ordinal", () => {
  it.each([[1, "1st"], [2, "2nd"], [3, "3rd"], [4, "4th"], [11, "11th"], [12, "12th"], [21, "21st"]])(
    "%i -> %s", (n, s) => expect(ordinal(n)).toBe(s),
  );
});

describe("team data", () => {
  it("has a map position for all 32 teams", () => {
    expect(Object.keys(teams)).toHaveLength(32);
    expect(Object.keys(teamPositions).sort()).toEqual(Object.keys(teams).sort());
  });
  it("picks a visible accent colour for dark primaries", () => {
    expect(accentColor("TOR")).toBe("#FFFFFF");
    expect(accentColor("EDM")).toBe("#FF4C00");
  });
});
