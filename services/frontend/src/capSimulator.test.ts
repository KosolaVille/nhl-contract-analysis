import { describe, expect, it } from "vitest";
import type { CapOutlook, NextContractRow } from "./api";
import {
  buildOptions, canSimulate, countUnpriced, dealLimits, formatPicks, matchesName, parseMillions, parsePicks, plan,
  priceFor, setPick, withDeal,
} from "./capSimulator";

const fa = (id: number, over: Partial<NextContractRow> = {}): NextContractRow => ({
  player_id: id, first_name: "A", last_name: `P${id}`, position: "C", position_group: "F", team_abbrev: "MIN",
  headshot_url: null, fa_status: "UFA", age: "28", current_cap_hit: "1000000", deserved_aav: "9000000",
  deserved_term: 4, likely_aav: "8000000", likely_term: 6, gap: null, likely_low: null, likely_high: null,
  likely_stay_aav: "7500000", likely_stay_term: 7, likely_new_aav: "8500000", likely_new_term: 5,
  likely_reported: null, extended: false, nhl_games: null, ...over,
});
const outlook = (over: Partial<CapOutlook["seasons"][number]> = {}): CapOutlook => {
  const s = { season_id: 20262027, salary_cap_upper: "104000000", cap_projected: false, committed: "90000000", space: "14000000", n_contracts: 22, expiring_ufa: 0, expiring_rfa: 0 };
  const p = { player_id: 1, first_name: "A", last_name: "B", headshot_url: null, end_season: 0, expiry_status: "UFA", signing_status: "UFA", has_nmc: false, has_ntc: false };
  return {
    team_abbrev: "MIN", cap_growth: 0.05,
    seasons: [s, { ...s, season_id: 20272028, salary_cap_upper: "113500000", committed: "60000000", n_contracts: 2, ...over }],
    players: [
      { ...p, player_id: 101, position: "L", cap_hits: ["1", "1"] },
      { ...p, player_id: 102, position: "D", cap_hits: ["1", "1"] },
      { ...p, player_id: 103, position: "G", cap_hits: ["1", null] }, // ends this season: not on next season's books
    ],
  };
};

describe("priceFor", () => {
  it("uses the same-team deal for own players and the new-team deal for others", () => {
    expect(priceFor(fa(1), true)).toEqual({ aav: 7_500_000, term: 7, basis: "likely" });
    expect(priceFor(fa(1), false)).toEqual({ aav: 8_500_000, term: 5, basis: "likely" });
  });
  it("falls back to the one likely deal of a goalie, then to deserved", () => {
    const goalie = fa(1, { likely_stay_aav: null, likely_stay_term: null, likely_new_aav: null, likely_new_term: null });
    expect(priceFor(goalie, true)).toEqual({ aav: 8_000_000, term: 6, basis: "likely" });
    expect(priceFor({ ...goalie, likely_aav: null, likely_term: null }, false)).toEqual({ aav: 9_000_000, term: 4, basis: "deserved" });
  });
});

describe("buildOptions", () => {
  it("splits own players from other teams' UFAs, leaves other RFAs out, dearest first", () => {
    const { own, market } = buildOptions([
      fa(1, { likely_stay_aav: "1000000" }), fa(2, { fa_status: "RFA" }),
      fa(3, { team_abbrev: "BOS" }), fa(4, { team_abbrev: "BOS", fa_status: "RFA" }), fa(5, { team_abbrev: "TOR", likely_new_aav: "9500000" }),
    ], outlook());
    expect(own.map((o) => o.row.player_id)).toEqual([2, 1]);
    expect(market.map((o) => o.row.player_id)).toEqual([5, 3]);
  });
});

describe("players already on next season's books", () => {
  it("are not offered again, so an extension newer than the model run is counted once", () => {
    expect(buildOptions([fa(101), fa(103)], outlook()).own.map((o) => o.row.player_id)).toEqual([103]);
  });
  it("counts expiring players without a price", () => {
    expect(countUnpriced(outlook(), [])).toBe(1);
    expect(countUnpriced(outlook(), buildOptions([fa(103)], outlook()).own)).toBe(0);
  });
});

describe("canSimulate", () => {
  it("needs the next cap and free agents of the right summer", () => {
    expect(canSimulate(outlook(), 20262027)).toBe(true);
    expect(canSimulate(outlook(), 20252026)).toBe(false);
    expect(canSimulate(outlook({ salary_cap_upper: null }), 20262027)).toBe(false);
  });
});

describe("picks in the address", () => {
  it("reads ids and own deals once each and drops junk", () => {
    expect(parsePicks("12,x,12_5000x2,-3,,7_19500x6,8_5x,0")).toEqual([
      { id: 12, deal: null }, { id: 7, deal: { aav: 19_500_000, term: 6 } },
    ]);
    expect(parsePicks(null)).toEqual([]);
  });
  it("writes what it reads", () => {
    expect(formatPicks(parsePicks("12,7_19500x6"))).toBe("12,7_19500x6");
  });
  it("signs a new player and changes the deal of a signed one in place", () => {
    const picks = parsePicks("1,2");
    expect(formatPicks(setPick(picks, { id: 1, deal: { aav: 2e6, term: 3 } }))).toBe("1_2000x3,2");
    expect(formatPicks(setPick(picks, { id: 3, deal: null }))).toBe("1,2,3");
  });
});

describe("own deals", () => {
  const cap = 113.5e6;
  it("reads millions with a point or a comma, inside the limits only", () => {
    const l = dealLimits(cap, true);
    expect(l).toEqual({ min: 900_000, max: 22_700_000, maxTerm: 7 });
    expect(parseMillions("19.5", l)).toBe(19_500_000);
    expect(parseMillions(" 19,5 ", l)).toBe(19_500_000);
    expect(parseMillions("0.9", l)).toBe(900_000);
    expect(parseMillions("22.7", l)).toBe(22_700_000);
    for (const bad of ["", "0.5", "22.8", "19500000", "abc", "1e1", "-3", "."]) expect(parseMillions(bad, l)).toBeNull();
  });
  it("replaces the model's deal but remembers it", () => {
    const { own, market } = buildOptions([fa(1), fa(2, { team_abbrev: "BOS" })], outlook());
    const mine = withDeal(own[0], { aav: 5e6, term: 7 }, cap);
    expect(mine).toMatchObject({ aav: 5e6, term: 7, basis: "custom", model: { aav: 7.5e6, term: 7 } });
    expect(plan(outlook(), [mine])!.own).toBe(5e6);
    // Seven years is only for a player's own team, and nobody gets more than the maximum.
    expect(withDeal(market[0], { aav: 5e6, term: 7 }, cap)).toBe(market[0]);
    expect(withDeal(own[0], { aav: 99e6, term: 1 }, cap)).toBe(own[0]);
    expect(withDeal(own[0], null, cap)).toBe(own[0]);
  });
});

describe("plan", () => {
  const { own, market } = buildOptions([fa(1), fa(2, { team_abbrev: "BOS", position: "D" })], outlook());
  it("adds the picked deals to next season's books", () => {
    const p = plan(outlook(), [...own, ...market])!;
    expect(p).toMatchObject({ cap: 113.5e6, committed: 60e6, own: 7.5e6, market: 8.5e6, total: 76e6, space: 37.5e6, roster: 4, openSpots: 19 });
    expect(p.perSpot).toBeCloseTo(37.5e6 / 19);
    expect(p.positions.map((g) => [g.key, g.n])).toEqual([["F", 2], ["D", 2], ["G", 0]]);
  });
  it("adds the estimate for players without a contract on file, and their roster spots", () => {
    const p = plan(outlook(), own, { n: 2, amount: 1.8e6 })!;
    expect(p).toMatchObject({ committed: 60e6, estimated: 1.8e6, total: 69.3e6, space: 44.2e6, roster: 5, openSpots: 18 });
  });
  it("goes over the cap with no money per spot, and counts no open spots on a full roster", () => {
    const over = plan(outlook({ committed: "110000000" }), own)!;
    expect(over.space).toBe(-4e6);
    expect(over.perSpot).toBeNull();
    const full = plan(outlook({ n_contracts: 23 }), own)!;
    expect(full).toMatchObject({ roster: 24, openSpots: 0, perSpot: null });
  });
  it("needs a known cap", () => {
    expect(plan(outlook({ salary_cap_upper: null }), [])).toBeNull();
  });
});

describe("matchesName", () => {
  it("ignores accents and case", () => {
    expect(matchesName(fa(1, { first_name: "Tomáš", last_name: "Hertl" }), " tomas h")).toBe(true);
    expect(matchesName(fa(1), "zzz")).toBe(false);
  });
  it("ignores punctuation and the order of the words", () => {
    const man = fa(1, { first_name: "Ryan", last_name: "O'Reilly" });
    expect(matchesName(man, "oreilly ryan")).toBe(true);
    expect(matchesName(man, "O’Reilly")).toBe(true);
    expect(matchesName(man, "ryan suter")).toBe(false);
    expect(matchesName(fa(2, { first_name: "Ryan", last_name: "Nugent-Hopkins" }), "nugent hopkins")).toBe(true);
    expect(matchesName(man, "O'Reilly, Ryan")).toBe(true);
    expect(matchesName(fa(3, { first_name: "Lars", last_name: "Ødegård" }), "odegard")).toBe(true);
    expect(matchesName(man, "")).toBe(true);
  });
});
