import { describe, expect, it } from "vitest";
import type { TradeCandidate } from "./api";
import { boardTeams, daysTo, filterBoard, fitReason, likelihoodClass, shortDate } from "./tradeBoard";

const p = (over: Partial<TradeCandidate>) => ({ position: "C", team: "PIT", linked: [], pending_ufa: false, ...over }) as TradeCandidate;
const board = [
  p({ player_id: 1, linked: ["OTT", "BOS"], pending_ufa: true }),
  p({ player_id: 2, position: "D", team: "OTT" }),
  p({ player_id: 3, position: "G", team: "DET", pending_ufa: true }),
];
const ids = (rows: TradeCandidate[]) => rows.map((r) => r.player_id);

describe("trade board", () => {
  it("filters by position, team and rentals", () => {
    expect(ids(filterBoard(board, {}))).toEqual([1, 2, 3]);
    expect(ids(filterBoard(board, { position: "F" }))).toEqual([1]);
    expect(ids(filterBoard(board, { position: "G" }))).toEqual([3]);
    expect(ids(filterBoard(board, { rentals: true }))).toEqual([1, 3]);
  });
  it("finds a team's own players and those linked to it", () => {
    expect(ids(filterBoard(board, { team: "OTT" }))).toEqual([1, 2]);
    expect(boardTeams(board)).toEqual(["BOS", "DET", "OTT", "PIT"]);
  });
  it("counts whole days to the deadline", () => {
    expect(daysTo("2027-03-01", new Date(2026, 11, 25, 23, 59))).toBe(66);
    expect(daysTo("2027-03-01", new Date(2027, 2, 1, 8))).toBe(0);
    expect(daysTo("2027-03-01", new Date(2027, 2, 2))).toBe(-1);
  });
  it("says why a team fits", () => {
    const fit = { team_abbrev: "OTT", room: "full" as const, rank: 23, playoff_share: 1 };
    expect(fitReason(fit, "D")).toBe("is in a playoff spot, ranks 23rd in the league on defense and has the cap room");
    expect(fitReason({ ...fit, rank: 12, playoff_share: 0, room: "retained" }, "L")).toBe(
      "is out of the playoffs now, ranks 12th in the league on the wing and has the cap room if his team keeps part of the salary",
    );
  });
  it("does not claim cap room it does not know", () => {
    const fit = { team_abbrev: "OTT", room: "unknown" as const, rank: 11, playoff_share: 0.4 };
    expect(fitReason(fit, "G")).toBe("is close to a playoff spot and ranks 11th in the league in goal");
  });
  it("formats dates and levels", () => {
    expect(shortDate("2026-12-01")).toBe("Dec 1");
    expect([75, 50, 20].map(likelihoodClass)).toEqual(["lk-high", "lk-mid", "lk-low"]);
  });
});
