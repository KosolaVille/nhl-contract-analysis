import { describe, expect, it } from "vitest";
import { contrast, TEAM_INFO, teamPaint } from "./teamInfo";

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
