// Beat the model: scoring, the result text and what the browser remembers. Pure, tested in quiz.test.ts.

import type { Quiz, QuizDeal } from "./api";
import { signedMoneyShort } from "./format";

/** Guesses are made in steps of $0.1M, so the model's number is rounded the same way. */
export const STEP = 100_000;
export const LOWEST = 1_000_000;
export const HIGHEST = 21_000_000;
export const START = 5_000_000;

export const modelGuess = (d: QuizDeal) => Math.round(Number(d.model_guess) / STEP) * STEP;
export const miss = (guess: number, d: QuizDeal) => Math.abs(guess - Number(d.cap_hit));

export type Winner = "you" | "model" | "tie";
export function winner(guess: number, d: QuizDeal): Winner {
  const gap = miss(guess, d) - miss(modelGuess(d), d);
  if (gap === 0) return "tie";
  return gap < 0 ? "you" : "model";
}

export interface Score {
  you: number;
  model: number;
  /** Dollars off, all deals together. */
  yourMiss: number;
  modelMiss: number;
}
export function score(guesses: number[], deals: QuizDeal[]): Score {
  const s: Score = { you: 0, model: 0, yourMiss: 0, modelMiss: 0 };
  guesses.forEach((g, i) => {
    const w = winner(g, deals[i]);
    if (w !== "tie") s[w] += 1;
    s.yourMiss += miss(g, deals[i]);
    s.modelMiss += miss(modelGuess(deals[i]), deals[i]);
  });
  return s;
}

export function verdict(s: Score): string {
  if (s.you === s.model) return `You tied the model, ${s.you}–${s.model}`;
  return s.you > s.model ? `You beat the model, ${s.you}–${s.model}` : `The model won, ${s.model}–${s.you}`;
}

const MARK: Record<Winner, string> = { you: "🟩", model: "🟥", tie: "⬜" };
/** What a visitor pastes to a friend: the result, never the answers. */
export function shareText(q: Quiz, guesses: number[]): string {
  const s = score(guesses, q.deals);
  return `Beat the model #${q.number}: ${verdict(s)}\n${guesses.map((g, i) => MARK[winner(g, q.deals[i])]).join("")}\nhttps://fairpuck.com/quiz${q.day === q.today ? "" : `?day=${q.day}`}`;
}

/** "$0.4M too high" */
export function offBy(guess: number, d: QuizDeal): string {
  const gap = guess - Number(d.cap_hit);
  if (gap === 0) return "exactly right";
  return `${signedMoneyShort(Math.abs(gap)).slice(1)} too ${gap > 0 ? "high" : "low"}`;
}

/** Whole years on the day he signed; null when the birth date is not known. */
export function ageAt(birth: string | null, signed: string): number | null {
  if (!birth) return null;
  const [by, bm, bd] = birth.split("-").map(Number);
  const [y, m, d] = signed.split("-").map(Number);
  return y - by - (m < bm || (m === bm && d < bd) ? 1 : 0);
}

export function dayBefore(iso: string): string {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() - 1);
  return d.toISOString().slice(0, 10);
}

/** A played or half-played day. The deals are kept too, so the result stays even if the day's list changes. */
export interface Round {
  quiz: Quiz;
  guesses: number[];
}
export type Saved = Record<string, Round>;
const KEEP = 60;

export function parseSaved(text: string | null): Saved {
  try {
    const all: unknown = JSON.parse(text ?? "{}");
    if (typeof all !== "object" || all === null || Array.isArray(all)) return {};
    return Object.fromEntries(
      Object.entries(all as Saved).filter(([, r]) => Array.isArray(r?.quiz?.deals) && Array.isArray(r.guesses) && r.guesses.length <= r.quiz.deals.length && r.guesses.every(Number.isFinite)),
    );
  } catch {
    return {};
  }
}

/** This round and the newest other days, so the browser's storage does not grow without end. */
export function withRound(saved: Saved, round: Round): Saved {
  const { [round.quiz.day]: _, ...others } = saved;
  const kept = Object.entries(others).sort(([a], [b]) => b.localeCompare(a)).slice(0, KEEP - 1);
  return { ...Object.fromEntries(kept), [round.quiz.day]: round };
}

/** The day as he left it, or a new round. `today` is always the present one: it may be tomorrow by now. */
export function resume(saved: Saved, fresh: Quiz): Round {
  const old = saved[fresh.day];
  return old ? { ...old, quiz: { ...old.quiz, today: fresh.today } } : { quiz: fresh, guesses: [] };
}

/** The visitor's guess added to what is saved. If another tab has got further on the same day, its round stands. */
export function addGuess(saved: Saved, round: Round, guess: number): Saved {
  const other = saved[round.quiz.day];
  if (other && other.guesses.length > round.guesses.length) return saved;
  return withRound(saved, { quiz: round.quiz, guesses: [...round.guesses, guess] });
}

export interface Tally {
  played: number;
  won: number;
  tied: number;
}
export function tally(saved: Saved): Tally {
  const t: Tally = { played: 0, won: 0, tied: 0 };
  for (const { quiz, guesses } of Object.values(saved)) {
    if (!guesses.length || guesses.length < quiz.deals.length) continue;
    const s = score(guesses, quiz.deals);
    t.played += 1;
    if (s.you > s.model) t.won += 1;
    if (s.you === s.model) t.tied += 1;
  }
  return t;
}
