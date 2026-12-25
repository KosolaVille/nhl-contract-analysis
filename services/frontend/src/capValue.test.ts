import { describe, expect, it } from "vitest";
import type { CapValuePlayer } from "./api";
import { closeAxis, leaguePerDollar, lineInside, median, sortTeams, teamCapValues } from "./capValue";

const M = 1_000_000;
let id = 0;
const player = (team: string, pay: number, value: number, more: Partial<CapValuePlayer> = {}): CapValuePlayer => ({
  player_id: ++id, first_name: "Test", last_name: `P${id}`, team_abbrev: team, position_group: "F",
  cap_hit: String(pay * M), value: String(value * M), value_margin: String(3 * M), entry_level: false, on_file: true, estimated: false, ...more,
});
const ALL = { position: "", noEntryLevel: false };

const players = [
  player("AAA", 10, 12),
  player("AAA", 1, 9, { entry_level: true }),
  player("BBB", 8, 12),
  player("BBB", 2, 1, { position_group: "D", value_margin: String(4 * M) }),
  player("BBB", 0.9, 5, { estimated: true, on_file: false, position_group: "G" }),
];

describe("teamCapValues", () => {
  it("ranks teams by what a dollar of cap hit buys", () => {
    const [a, b] = teamCapValues(players, ALL);
    expect([a.team, a.rank, a.paid, a.worth, a.surplus]).toEqual(["AAA", 1, 11 * M, 21 * M, 10 * M]);
    expect(a.perDollar).toBeCloseTo(21 / 11);
    expect([b.team, b.rank, b.players, b.estimated]).toEqual(["BBB", 2, 3, 1]);
  });

  it("can leave out entry-level deals and players without a contract on file", () => {
    const [b, a] = teamCapValues(players, { position: "", noEntryLevel: true });
    expect([b.team, b.paid, b.worth, b.estimated]).toEqual(["BBB", 10 * M, 13 * M, 0]);
    expect([a.team, a.perDollar]).toEqual(["AAA", 1.2]);
  });

  it("keeps a signed player who only lacks a model value", () => {
    const signed = [player("AAA", 1, 1, { estimated: true })];
    expect(teamCapValues(signed, { position: "", noEntryLevel: true })[0].estimated).toBe(1);
  });

  it("compares one position, without the teams that have nobody there", () => {
    expect(teamCapValues(players, { position: "D", noEntryLevel: false }).map((r) => r.team)).toEqual(["BBB"]);
  });

  it("adds up the uncertainty as squares", () => {
    const [b] = teamCapValues(players.slice(2, 4), ALL);
    expect(b.margin).toBeCloseTo(5 / 10);
  });

  it("names only players worth more than they cost, best first", () => {
    const b = teamCapValues(players, ALL)[1];
    expect(b.top.map((p) => p.position_group)).toEqual(["G", "F"]);
    const many = [1, 5, 3].map((v) => player("AAA", 1, 1 + v));
    expect(teamCapValues(many, ALL)[0].top.map((p) => Number(p.value) / M)).toEqual([6, 4]);
  });

  it("sorts by another column but keeps the rank", () => {
    const rows = teamCapValues([...players, player("CCC", 30, 31), player("DDD", 1, 5)], ALL);
    expect(rows.map((r) => r.team)).toEqual(["DDD", "AAA", "BBB", "CCC"]);
    expect(sortTeams(rows, "paid").map((r) => [r.team, r.rank])).toEqual([["CCC", 4], ["AAA", 2], ["BBB", 3], ["DDD", 1]]);
    expect(sortTeams(rows, "surplus").map((r) => r.team)).toEqual(["AAA", "BBB", "DDD", "CCC"]);
  });

  it("weighs the league average by money", () => {
    expect(leaguePerDollar(teamCapValues(players, ALL))).toBeCloseTo(39 / 21.9);
  });
});

describe("chart geometry", () => {
  it("puts round ticks inside an axis close to the data", () => {
    const a = closeAxis([81 * M, 111 * M], 8);
    expect(a.lo).toBeCloseTo(78.6 * M);
    expect(a.ticks).toEqual([80, 85, 90, 95, 100, 105, 110].map((t) => t * M));
  });
  it("clips a line to the plot", () => {
    const x = { lo: 80, hi: 110, ticks: [] };
    const y = { lo: 90, hi: 120, ticks: [] };
    expect(lineInside(1, x, y)).toEqual({ x1: 90, y1: 90, x2: 110, y2: 110 });
    expect(lineInside(3, x, y)).toBeNull();
  });
  it("takes the median", () => {
    expect([median([3, 1, 2]), median([4, 1, 2, 3])]).toEqual([2, 2.5]);
  });
});
