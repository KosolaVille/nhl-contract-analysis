import { describe, expect, it } from "vitest";
import type { PaidOffPlayer } from "./api";
import { amounts, day, filtered, latest, line, nextUp, standing, summary, wholePct } from "./paidOff";

const player = (over: Partial<PaidOffPlayer> = {}): PaidOffPlayer => ({
  contract_id: 1, player_id: 1, first_name: "Test", last_name: "Player", position: "C", current_team_abbrev: "TOR", headshot_url: null,
  cap_hit: "4000000", value: "6000000", earned: "3000000", paid: false, paid_on: null, games_to_go: 12, ...over,
});
const paid = (on: string | null, over: Partial<PaidOffPlayer> = {}) => player({ paid: true, paid_on: on, games_to_go: null, ...over });
const short = player({ value: "2500000", games_to_go: null });

describe("line", () => {
  it("says when, how soon, or how much of it", () => {
    expect(line(paid("2027-01-05"))).toBe("Paid off on Jan 5");
    expect(line(paid(null))).toBe("Already paid off");
    expect(line(player())).toBe("About 12 games to go");
    expect(line(player({ games_to_go: 1 }))).toBe("About 1 game to go");
    expect(line(short)).toBe("On pace to earn 62%");
    expect(line(player({ value: "4010000", earned: "3970000", games_to_go: null }))).toBe("Earned 99%");
  });
  it("never rounds up to 100%", () => {
    expect(wholePct(0.999)).toBe("99%");
    expect(wholePct(0.29)).toBe("29%");
  });
  it("keeps the calendar day", () => expect(day("2027-01-01")).toBe("Jan 1"));
});

describe("lists", () => {
  const all = [
    paid(null, { contract_id: 1 }), paid("2027-01-03", { contract_id: 2 }), paid("2027-01-05", { contract_id: 3 }),
    paid("2027-01-05", { contract_id: 4, cap_hit: "9000000" }), player({ contract_id: 5 }), player({ contract_id: 6, games_to_go: 2, position: "D" }), { ...short, contract_id: 7 },
  ];
  const ids = (ps: PaidOffPlayer[]) => ps.map((p) => p.contract_id);
  it("puts the newest pass first and leaves out those without a day", () => expect(ids(latest(all, 5))).toEqual([4, 3, 2]));
  it("puts the closest first and leaves out those who fall short", () => expect(ids(nextUp(all, 5))).toEqual([6, 5]));
  it("filters", () => {
    expect(ids(filtered(all, { position: "D", team: "", standing: "" }))).toEqual([6]);
    expect(ids(filtered(all, { position: "", team: "TOR", standing: "short" }))).toEqual([7]);
    expect(filtered(all, { position: "", team: "BOS", standing: "" })).toEqual([]);
  });
  it("sums up", () => {
    expect(all.map(standing).filter((s) => s === "paid")).toHaveLength(4);
    expect(summary({ season_id: 1, season_progress: "0.4464", as_of: null, tracked_since: null, n_players: 7, n_paid: 4, players: all })).toBe(
      "4 of 7 players have already earned the whole season's pay, with 45% of the season played.",
    );
    expect(amounts(player())).toBe("$3M of his $4M cap hit");
    expect(amounts(paid(null, { earned: "5000000" }))).toBe("$5M, against a $4M cap hit");
  });
});
