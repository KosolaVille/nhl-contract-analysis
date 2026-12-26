import { describe, expect, it } from "vitest";
import { colorDistance, contrast, gameColors, MIN_GAME_DISTANCE, MIN_LARGE_DISTANCE, TEAM_INFO, teamPaint } from "./teamInfo";

describe("teamPaint", () => {
  it.each(Object.keys(TEAM_INFO))("%s: text reads on the team colour", (abbrev) => {
    const { paint, ink } = teamPaint(abbrev);
    expect(paint).toBe(TEAM_INFO[abbrev].primary);
    expect(contrast(paint, ink)).toBeGreaterThanOrEqual(4.5);
    // The big team letters behind the text: 5 % ink on the paint, as in paint.css.
    const mark = `#${[1, 3, 5].map((i) => Math.round(parseInt(ink.slice(i, i + 2), 16) * 0.05 + parseInt(paint.slice(i, i + 2), 16) * 0.95).toString(16).padStart(2, "0")).join("")}`;
    expect(contrast(mark, ink)).toBeGreaterThanOrEqual(4.5);
  });

  it("uses the club's own dark colour on a bright one", () => {
    expect(teamPaint("EDM")).toEqual({ paint: "#FF4C00", ink: "#041E42" });
  });

  it("has a neutral look for a player without a team", () => {
    expect(teamPaint(null)).toEqual({ paint: "#13294a", ink: "#ffffff" });
  });
});

describe("gameColors", () => {
  it("tells the two teams apart in every possible game", () => {
    const teams = Object.keys(TEAM_INFO);
    for (const home of teams) {
      for (const away of teams.filter((t) => t !== home)) {
        const c = gameColors(away, home);
        expect(colorDistance(c.away.paint, c.home.paint), `${away} at ${home}`).toBeGreaterThanOrEqual(MIN_GAME_DISTANCE);
        for (const s of [c.away, c.home]) expect(contrast(s.paint, s.ink), `${away} at ${home}`).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it("changes only the visitor, and only when the colours clash", () => {
    expect(gameColors("NYI", "BOS")).toEqual({ away: teamPaint("NYI"), home: teamPaint("BOS") });
    const reds = gameColors("DET", "CHI");
    expect(reds.home).toEqual(teamPaint("CHI"));
    expect(reds.away.paint).toBe("#FFFFFF");
  });

  it("lets orange face red on large areas, but never two reds", () => {
    expect(gameColors("CHI", "EDM", MIN_LARGE_DISTANCE).away).toEqual(teamPaint("CHI"));
    expect(gameColors("CHI", "DET", MIN_LARGE_DISTANCE).away.paint).not.toBe(teamPaint("CHI").paint);
    expect(gameColors("CAR", "MTL", MIN_LARGE_DISTANCE).away.paint).not.toBe(teamPaint("CAR").paint);
    // Two players of the same team.
    const same = gameColors("EDM", "EDM", MIN_LARGE_DISTANCE);
    expect(colorDistance(same.away.paint, same.home.paint)).toBeGreaterThanOrEqual(MIN_LARGE_DISTANCE);
  });

  it("copes with unknown teams", () => {
    const c = gameColors("XXX", "YYY");
    expect(colorDistance(c.away.paint, c.home.paint)).toBeGreaterThanOrEqual(MIN_GAME_DISTANCE);
  });

  it("measures distance on the usual scale", () => {
    expect(colorDistance("#000000", "#ffffff")).toBeCloseTo(100, 0);
    expect(colorDistance("#cc0000", "#cc0000")).toBe(0);
  });
});
