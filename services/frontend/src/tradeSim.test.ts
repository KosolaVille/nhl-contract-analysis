import { describe, expect, it } from "vitest";
import type { TradeAssets, TradePlayer } from "./api";
import { capState, describe as say, changeTeam, draftYears, evaluate, formatPieces, stepOf, parsePieces, readTrade, verdict, writeTrade, type Piece, type Trade } from "./tradeSim";

const man = (player_id: number, team: string, over: Partial<TradePlayer> = {}) =>
  ({ player_id, last_name: `P${player_id}`, current_team_abbrev: team, cap_hit: "5000000", value: "6000000", market: 40, ...over }) as TradePlayer;
const data = {
  season_id: 20262027,
  no_contract_cap_hit: 900_000,
  picks: { 1: 100, 2: 35, 3: 15, 4: 8, 5: 5, 6: 3, 7: 2 },
  prospects: { A: 100, B: 35, C: 8 },
  scale: [{ label: "late", points: 3, below: 6 }, { label: "4th", points: 8, below: 11 }, { label: "2nd", points: 35, below: 80 }, { label: "1st", points: 100, below: null }],
  teams: [{ team_abbrev: "PIT", space: "1000000" }, { team_abbrev: "OTT", space: "3000000" }],
  players: [man(8000001, "PIT"), man(8000002, "OTT", { cap_hit: "2000000", value: "1000000", market: 10 }), man(8000003, "PIT", { market: null, cap_hit: null, value: null })],
} as unknown as TradeAssets;
const player = (id: number, keep = 0, worth: number | null = null): Piece => ({ kind: "player", id, keep, worth });
const first: Piece = { kind: "pick", year: 2027, round: 1 };
const trade = (a: Piece[], b: Piece[]): Trade => ({ teams: ["PIT", "OTT"], sends: [a, b] });

describe("trade address", () => {
  it("round-trips players, picks and prospects", () => {
    const pieces: Piece[] = [player(8000001, 50, 2), player(8000002), first, { kind: "prospect", grade: "A" }];
    expect(formatPieces(pieces)).toBe("8000001k50w2,8000002,2027.1,A");
    expect(parsePieces(formatPieces(pieces))).toEqual(pieces);
  });
  it("drops what it does not know and a player listed twice", () => {
    expect(parsePieces("8000001k40,8000001,2027.9,x,,<b>")).toEqual([player(8000001)]);
    expect(parsePieces(null)).toEqual([]);
  });
});

describe("trade in the address", () => {
  const read = (q: string) => readTrade(new URLSearchParams(q), data, ["OTT", "PIT", "DAL"]);
  it("falls back to two different known teams", () => {
    expect(read("").teams).toEqual(["PIT", "OTT"]);
    expect(read("b=PIT").teams).toEqual(["OTT", "PIT"]);
    expect(read("a=OTT&b=OTT").teams).toEqual(["OTT", "PIT"]);
    expect(read("a=XXX&b=DAL").teams).toEqual(["PIT", "DAL"]);
  });
  it("drops a player who is not on that team", () => {
    expect(read("a=PIT&b=OTT&as=8000002,2027.1&bs=8000002").sends).toEqual([[first], [player(8000002)]]);
  });
  it("writes what it reads, and a new team starts empty", () => {
    const t = read("a=PIT&b=OTT&as=8000001k25&bs=2027.1");
    expect(readTrade(writeTrade(t), data, ["OTT", "PIT"])).toEqual(t);
    expect(changeTeam(t, 0, "DAL")).toEqual({ teams: ["DAL", "OTT"], sends: [[], [first]] });
  });
});

describe("evaluate", () => {
  it("moves cap hits, with the kept part staying behind", () => {
    const [pit, ott] = evaluate(trade([player(8000001, 50)], [player(8000002), first]), data);
    expect(pit).toMatchObject({ payroll: -500_000, spaceAfter: 1_500_000, roster: 0, value: -5_000_000, points: 40 });
    expect(ott).toMatchObject({ payroll: 500_000, spaceAfter: 2_500_000, value: 5_000_000, points: 110 });
  });
  it("says when a team goes over the cap, or was over it already", () => {
    const [pit, ott] = evaluate(trade([player(8000001)], []), data);
    expect([capState(pit), capState(ott)]).toEqual(["fits", "over"]);
    const over = { ...data, teams: [{ team_abbrev: "PIT", space: "-9000000" }, data.teams[1]] };
    expect(capState(evaluate(trade([player(8000001)], []), over)[0])).toBe("relief");
  });
  it("assumes the usual cap hit for a player without a contract, and says so", () => {
    const [pit] = evaluate(trade([player(8000003)], [first]), data);
    expect(pit).toMatchObject({ payroll: -900_000, moneyKnown: false, valueKnown: false, unpriced: ["P8000003"] });
  });
});

describe("verdict", () => {
  const judge = (a: Piece[], b: Piece[]) => verdict(evaluate(trade(a, b), data), [a, b]);
  it("needs something from both teams, and a value for everyone", () => {
    expect(judge([first], []).level).toBe("empty");
    expect(judge([player(8000003)], [first]).level).toBe("unpriced");
    expect(judge([player(8000003, 0, 3)], [first]).level).toBe("even");
  });
  it("names the team that receives more only when the gap is wide", () => {
    const second: Piece = { ...first, round: 2 } as Piece;
    expect(judge([player(8000001)], [second])).toEqual({ winner: null, level: "even" });
    expect(judge([player(8000001)], [second, second])).toEqual({ winner: 0, level: "leans" });
    expect(judge([first, first], [player(8000001, 0, 2)])).toEqual({ winner: 1, level: "clear" });
  });
});

it("knows the next drafts and the nearest step", () => {
  expect(draftYears(20262027)).toEqual([2027, 2028, 2029]);
  expect([1, 5, 8, 30, 500].map((p) => stepOf(p, data.scale))).toEqual([0, 0, 1, 2, 3]);
  expect([say(90, data.scale), say(400, data.scale)]).toEqual(["about 1st", "more than 1st"]);
});
