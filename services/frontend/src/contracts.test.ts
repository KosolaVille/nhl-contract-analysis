import { describe, expect, it } from "vitest";
import type { Contract } from "./api";
import { lastSeason, seasonOn, splitContracts } from "./contracts";

const contract = (start_season: number, length_years: number): Contract => ({
  contract_id: start_season, start_season, length_years, cap_hit: "1000000", cap_hit_pct: null,
  signing_status: "UFA", expiry_status: null, signing_team_abbrev: null, has_nmc: false, has_ntc: false,
});

describe("contracts", () => {
  it("turns the season over on 1 July", () => {
    expect(seasonOn(new Date(2026, 11, 22))).toBe(20262027);
    expect(seasonOn(new Date(2027, 5, 30))).toBe(20262027);
    expect(seasonOn(new Date(2027, 6, 1))).toBe(20272028);
  });

  it("keeps the contract in force apart from a signed extension", () => {
    const now = contract(20212022, 6);
    const next = contract(20272028, 8);
    expect(splitContracts([next, now], 20262027)).toEqual({ current: now, upcoming: next });
    expect(splitContracts([next, now], 20272028)).toEqual({ current: next, upcoming: undefined });
    expect(lastSeason(next)).toBe(20342035);
  });

  it("shows no current contract when only the extension is known", () => {
    const next = contract(20272028, 5);
    expect(splitContracts([next], 20262027)).toEqual({ current: undefined, upcoming: next });
    expect(splitContracts([contract(20202021, 2)], 20262027)).toEqual({ current: undefined, upcoming: undefined });
  });
});
