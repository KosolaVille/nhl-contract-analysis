import { describe, expect, it } from "vitest";
import type { CapOutlookPlayer } from "./api";
import { cellFor, groupByPosition, groupTotals } from "./capOutlook";

const seasons = [20262027, 20272028, 20282029, 20292030];
const p = (position: string, cap_hits: (string | null)[], end_season: number, expiry_status: string | null = "UFA"): CapOutlookPlayer => ({
  player_id: 1, first_name: "A", last_name: position, position, headshot_url: null, cap_hits,
  end_season, expiry_status, signing_status: "UFA", has_nmc: false, has_ntc: false,
});

describe("cellFor", () => {
  it("shows cap hits, then the free-agent status the season after, then nothing", () => {
    const r = p("C", ["5000000", "5000000", null, null], 20272028, "RFA");
    expect(cellFor(r, seasons, 0)).toEqual({ kind: "hit", capHit: "5000000", last: false });
    expect(cellFor(r, seasons, 1)).toEqual({ kind: "hit", capHit: "5000000", last: true });
    expect(cellFor(r, seasons, 2)).toEqual({ kind: "free", status: "RFA" });
    expect(cellFor(r, seasons, 3)).toEqual({ kind: "empty" });
  });
  it("labels an unknown expiry status as FA", () => {
    const r = p("G", ["900000", null, null, null], 20262027, null);
    expect(cellFor(r, seasons, 1)).toEqual({ kind: "free", status: "FA" });
  });
  it("shows no status after a deal that runs past the table", () => {
    const r = p("D", ["1", "1", "1", "1"], 20322033);
    expect(cellFor(r, seasons, 3)).toEqual({ kind: "hit", capHit: "1", last: false });
  });
});

describe("groupByPosition", () => {
  it("groups forwards, defense and goalies and drops empty groups", () => {
    const groups = groupByPosition([p("D", [], 0), p("L", [], 0), p("C", [], 0)]);
    expect(groups.map((g) => g.label)).toEqual(["Forwards", "Defense"]);
    expect(groups[0].rows.map((r) => r.position)).toEqual(["L", "C"]);
  });
});

describe("groupTotals", () => {
  it("sums cap hits per season, treating gaps as zero", () => {
    expect(groupTotals([p("C", ["2", null], 0), p("L", ["3", "4"], 0)], 2)).toEqual([5, 4]);
  });
});
