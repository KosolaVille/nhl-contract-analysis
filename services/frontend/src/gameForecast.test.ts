import { describe, expect, it } from "vitest";
import type { ForecastGoalie, ForecastSide, ForecastSkater, GameForecast, GameForecastDetail } from "./api";
import { bench, causes, chances, effect, homeWin, isStarted, payroll, pickDay, points, readLineups, savedLineups, swap, writeLineups } from "./gameForecast";

const skater = (player_id: number, over: Partial<ForecastSkater> = {}) =>
  ({ player_id, last_name: `P${player_id}`, group: "F", position: "C", seconds: 1000, gar60: 0, plays: true, cap_hit: "1000000", ...over }) as ForecastSkater;
const goalie = (player_id: number, rate: number) => ({ player_id, rate, cap_hit: "2000000" }) as ForecastGoalie;
const side = (team: string, first: number): ForecastSide => ({
  team,
  base: 0,
  starter: first + 90,
  skaters: [
    skater(first, { gar60: 0.6 }), skater(first + 1), skater(first + 2, { group: "D", position: "D" }),
    skater(first + 3, { plays: false, seconds: 500, cap_hit: null }), skater(first + 4, { plays: false, seconds: 800 }),
    skater(first + 5, { plays: false, group: "D", position: "D" }),
  ],
  goalies: [goalie(first + 90, 0.05), goalie(first + 91, -0.02)],
});
const game = {
  home: side("TOR", 100), away: side("BOS", 200), coef: { lineup: 0.3, lineup_change: 0.3, goalie: 0.8 }, ice: 0.14, form: 0, rest: 0,
} as unknown as GameForecastDetail;
const saved = savedLineups(game);

describe("win chance", () => {
  it("is home ice alone when the teams are equal", () => {
    expect(homeWin(game, saved)).toBeCloseTo(1 / (1 + Math.exp(-0.14)), 10);
  });
  it("matches the model's sum", () => {
    // home: 0.6 * 1/3 of the minutes * 5 = 1 goal, away none, weights 0.3 + 0.3
    const away = { ...saved, away: swap(saved.away, 200, 204) };
    expect(homeWin(game, away)).toBeCloseTo(1 / (1 + Math.exp(-(0.14 + 0.6))), 10);
  });
  it("shares the ice time again after a swap", () => {
    // 204 plays 800 s, so the others get a bit more of the 18,000
    const now = { ...saved, home: swap(saved.home, 101, 104) };
    expect(homeWin(game, now)).toBeGreaterThan(homeWin(game, saved));
  });
  it("drops with the backup in goal", () => {
    expect(homeWin(game, { ...saved, home: { ...saved.home, goalie: 191 } })).toBeLessThan(homeWin(game, saved));
  });
});

describe("one player's part", () => {
  it("is positive for a good player on either team and nil at replacement level", () => {
    const h = effect(game, saved, "home", 100);
    expect(h).toBeGreaterThan(0.1);
    expect(effect(game, saved, "away", 200)).toBeGreaterThan(0.1);
    expect(effect(game, saved, "home", 101)).toBe(0);
    expect(effect(game, saved, "home", 190)).toBeGreaterThan(0);
  });
  it("does not mix up a goalie and a skater", () => {
    expect(effect(game, saved, "away", 290)).toBeCloseTo(effect(game, saved, "home", 190), 2);
  });
  it("names home ice as the only cause between equal teams", () => {
    const c = causes(game, saved);
    expect(c.ice).toBeCloseTo(homeWin(game, saved) - 0.5, 10);
    expect([c.form, c.rest]).toEqual([0, 0]);
    expect(c.skaters).toBeCloseTo(0, 10);
  });
});

describe("lineup in the address", () => {
  const read = (q: string) => readLineups(new URLSearchParams(q), game);
  it("round-trips swaps and the goalie", () => {
    const now = { home: { ...swap(swap(saved.home, 100, 103), 102, 105), goalie: 191 }, away: swap(saved.away, 201, 204) };
    const q = writeLineups(game, now).toString();
    expect(read(q)).toEqual(now);
    expect(writeLineups(game, saved).toString()).toBe("");
  });
  it("keeps the same number of forwards and defencemen", () => {
    const now = { ...saved, home: swap(swap(saved.home, 102, 105), 100, 104) };
    expect(writeLineups(game, now).get("home")).toBe("100.104,102.105");
  });
  it("drops what cannot be", () => {
    for (const q of ["home=100.105", "home=100.101", "home=1.2,x,", "home=103.104", "homegoalie=290", "home=100.204"]) expect(read(q)).toEqual(saved);
  });
});

it("lists the bench by ice time and job", () => {
  expect(bench(game.home, saved.home, "F").map((p) => p.player_id)).toEqual([104, 103]);
  expect(bench(game.home, saved.home, "D").map((p) => p.player_id)).toEqual([105]);
});

it("knows a game has started from the clock too", () => {
  const at = (h: number, game_state = "FUT") => ({ game_state, start_time_utc: new Date(h * 3600_000).toISOString() });
  expect([isStarted(at(1), 2 * 3600_000), isStarted(at(3), 2 * 3600_000), isStarted(at(1, "OFF"), 2 * 3600_000)]).toEqual([true, false, false]);
});

it("adds up the pay on the ice", () => {
  expect(payroll(game.home, saved.home)).toEqual({ total: 5_000_000, unknown: 0 });
  expect(payroll(game.home, swap(saved.home, 100, 103))).toEqual({ total: 4_000_000, unknown: 1 });
});

it("formats chances, points and days", () => {
  expect(chances(0.555)).toEqual({ home: 56, away: 44 });
  expect([points(0.0123), points(-0.004), points(0.0002)]).toEqual(["+1.2", "−0.4", "0.0"]);
});

describe("pickDay", () => {
  const g = (game_date: string, game_state: string) => ({ game_date, game_state, start_time_utc: `${game_date}T23:00:00Z` }) as GameForecast;
  const now = Date.parse("2026-12-26T12:00:00Z");
  const games = [g("2026-12-24", "OFF"), g("2026-12-25", "OFF"), g("2026-12-26", "OFF"), g("2026-12-26", "LIVE"), g("2026-12-27", "FUT")];

  it("opens on the first day that is not over and lists results latest first", () => {
    const p = pickDay(games, null, now);
    expect(p).toMatchObject({ coming: ["2026-12-26", "2026-12-27"], results: ["2026-12-25", "2026-12-24"], day: "2026-12-26" });
    expect(p.games).toHaveLength(2);
  });

  it("shows the asked day, and ignores one without games", () => {
    expect(pickDay(games, "2026-12-24", now).day).toBe("2026-12-24");
    expect(pickDay(games, "2026-01-01", now).day).toBe("2026-12-26");
  });

  it("does not open on an old day because of a postponed game", () => {
    const p = pickDay([g("2026-12-24", "FUT"), ...games.slice(2)], null, now);
    expect(p.day).toBe("2026-12-26");
    expect(p.coming[0]).toBe("2026-12-24");
    expect(pickDay([g("2026-12-24", "FUT"), g("2026-12-25", "OFF")], null, now).day).toBe("2026-12-25");
  });

  it("falls back to the latest results, or nothing", () => {
    expect(pickDay(games.slice(0, 2), null, now).day).toBe("2026-12-25");
    expect(pickDay([], null, now)).toEqual({ coming: [], results: [], day: null, games: [] });
  });
});
