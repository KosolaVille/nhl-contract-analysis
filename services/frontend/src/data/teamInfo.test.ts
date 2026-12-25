import { describe, expect, it } from "vitest";
import { contrast, TEAM_INFO, teamPaint } from "./teamInfo";

describe("teamPaint", () => {
  it.each(Object.keys(TEAM_INFO))("%s: text reads on the team colour", (abbrev) => {
    const { paint, ink } = teamPaint(abbrev);
    expect(paint).toBe(TEAM_INFO[abbrev].primary);
    expect(contrast(paint, ink)).toBeGreaterThanOrEqual(4.5);
  });

  it("uses the club's own dark colour on a bright one", () => {
    expect(teamPaint("EDM")).toEqual({ paint: "#FF4C00", ink: "#041E42" });
  });

  it("has a neutral look for a player without a team", () => {
    expect(teamPaint(null)).toEqual({ paint: "#13294a", ink: "#ffffff" });
  });
});
