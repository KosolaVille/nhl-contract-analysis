// Risers and fallers of the week: the texts beside the numbers. Pure, tested in movers.test.ts.

import type { Mover, Movers } from "./api";
import { FACTOR_WORDS } from "./explain";
import { toi } from "./format";

const WEEK = 7;
const WORDS: Record<string, string> = { ...FACTOR_WORDS, ice_time: "ice time" };

/** "Up most in passing and finishing.": why the value moved. */
export function why(m: Mover): string {
  if (m.games === 0 && Number(m.change) < 0) return "Did not play on the days counted.";
  const words = m.reasons.map(([key]) => WORDS[key]).filter(Boolean);
  if (!words.length) return "Small changes in many parts of his game.";
  return `${Number(m.change) > 0 ? "Up" : "Down"} most in ${words.join(" and ")}.`;
}

/** "3 games, 18:20 a game"; nothing when he did not play or it is not known. */
export function workload(m: Mover): string | null {
  if (!m.games) return null;
  const games = m.games === 1 ? "1 game" : `${m.games} games`;
  return m.toi_per_game_sec === null ? games : `${games}, ${toi(m.toi_per_game_sec)} a game`;
}

export const day = (iso: string) => new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" });

/** What the comparison covers, said plainly when it is less than a whole week. */
export function coverage(w: Movers): string {
  if (!w.since || !w.until) return "";
  const span = `${day(w.since)} to ${day(w.until)}`;
  const runs = w.left_out === 1 ? "One update was" : `${w.left_out} updates were`;
  if (w.left_out) return `${span}. ${runs} left out, because more than the games had changed, such as the model itself.`;
  if (w.nights === 0) return `${span}: no new games yet.`;
  if (w.nights < WEEK) return `${span}: ${w.nights === 1 ? "one day" : `${w.nights} days`} of games so far, not yet a whole week.`;
  return `${span}.`;
}
