import { describe, expect, it } from "vitest";
import type { Quiz, QuizDeal } from "./api";
import { addGuess, ageAt, dayBefore, modelGuess, offBy, parseSaved, resume, score, shareText, tally, verdict, winner, withRound, type Saved } from "./quiz";

const deal = (cap: number, model: number): QuizDeal => ({
  contract_id: cap, player_id: 1, first_name: "Test", last_name: "Player", position: "C", current_team_abbrev: "TOR", headshot_url: null, birth_date: "1997-01-13",
  signed: "2025-07-01", start_season: 20252026, term: 4, fa_status: "UFA", signing_team_abbrev: "TOR", salary_cap: "95500000", seasons: [],
  cap_hit: String(cap), model_guess: String(model),
});
const quiz = (day = "2026-12-28"): Quiz => ({
  day, number: 3, first_day: "2026-12-26", today: day,
  deals: [deal(5_000_000, 5_540_000), deal(8_000_000, 6_000_000), deal(3_000_000, 3_000_000)],
});

describe("scoring", () => {
  it("rounds the model's number to the visitor's steps", () => expect(modelGuess(deal(5e6, 5_540_000))).toBe(5_500_000));
  it("gives the deal to the closer guess", () => {
    const d = deal(5e6, 5_540_000);
    expect([winner(4_600_000, d), winner(4_500_000, d), winner(4_400_000, d)]).toEqual(["you", "tie", "model"]);
  });
  it("adds up a day", () => {
    const s = score([5_000_000, 7_000_000, 4_000_000], quiz().deals);
    expect(s).toEqual({ you: 2, model: 1, yourMiss: 2_000_000, modelMiss: 2_500_000 });
    expect(verdict(s)).toBe("You beat the model, 2–1");
    expect(verdict({ ...s, you: 0 })).toBe("The model won, 1–0");
    expect(verdict({ ...s, you: 1 })).toBe("You tied the model, 1–1");
  });
  it("says how far off", () => {
    const d = deal(5e6, 5e6);
    expect([offBy(5.4e6, d), offBy(3.5e6, d), offBy(5e6, d)]).toEqual(["$400K too high", "$1.5M too low", "exactly right"]);
  });
  it("shares the result without the answers", () => {
    const text = shareText(quiz(), [5_000_000, 5_000_000, 3_000_000]);
    expect(text).toBe("Beat the model #3: You tied the model, 1–1\n🟩🟥⬜\nhttps://fairpuck.com/quiz");
    expect(shareText({ ...quiz(), today: "2026-12-30" }, [5_000_000])).toMatch(/quiz\?day=2026-12-28$/);
  });
});

describe("dates", () => {
  it("counts whole years on the day he signed", () => {
    expect(ageAt("1997-07-01", "2025-07-01")).toBe(28);
    expect(ageAt("1997-07-02", "2025-07-01")).toBe(27);
    expect(ageAt(null, "2025-07-01")).toBeNull();
  });
  it("steps back over a year", () => expect(dayBefore("2027-01-01")).toBe("2026-12-31"));
});

describe("what the browser remembers", () => {
  it("survives junk", () => {
    expect(parseSaved(null)).toEqual({});
    expect(parseSaved("{oops")).toEqual({});
    expect(parseSaved("[1]")).toEqual({});
    expect(parseSaved('{"a":null,"b":{"quiz":{"deals":[]},"guesses":[1]}}')).toEqual({});
  });
  it("counts finished days only", () => {
    let s: Saved = withRound({}, { quiz: quiz("2026-12-26"), guesses: [5e6, 8e6, 3e6] });
    s = withRound(s, { quiz: quiz("2026-12-27"), guesses: [5e6] });
    expect(tally(parseSaved(JSON.stringify(s)))).toEqual({ played: 1, won: 1, tied: 0 });
  });
  it("forgets the oldest days", () => {
    let s: Saved = {};
    for (let i = 1; i <= 70; i++) s = withRound(s, { quiz: quiz(`2027-${String(Math.ceil(i / 28)).padStart(2, "0")}-${String(((i - 1) % 28) + 1).padStart(2, "0")}`), guesses: [] });
    expect(Object.keys(s)).toHaveLength(60);
    expect(s["2027-01-01"]).toBeUndefined();
    // An old day played now is kept, although sixty newer ones are saved.
    expect(withRound(s, { quiz: quiz("2026-12-26"), guesses: [1] })["2026-12-26"]).toBeDefined();
  });
  it("goes on with the saved deals but knows that the day has changed", () => {
    const saved = withRound({}, { quiz: quiz(), guesses: [5e6] });
    const got = resume(saved, { ...quiz(), today: "2026-12-29", deals: [] });
    expect([got.guesses, got.quiz.deals.length, got.quiz.today]).toEqual([[5e6], 3, "2026-12-29"]);
    expect(resume({}, quiz()).guesses).toEqual([]);
  });
  it("does not let a second tab replay a day", () => {
    const round = { quiz: quiz(), guesses: [5e6] };
    const further = withRound({}, { quiz: quiz(), guesses: [4e6, 8e6, 3e6] });
    expect(addGuess(further, round, 7e6)).toBe(further);
    expect(addGuess(withRound({}, round), round, 7e6)["2026-12-28"].guesses).toEqual([5e6, 7e6]);
  });
});
