// Words and numbers of the lineup card. Pure functions, unit-tested in lineup.test.ts.
import type { LatestLineup, LineupPlayer, LineupUnit } from "./api";

/** Below this a line's share of expected goals says more about luck than about the line. */
export const MIN_TOGETHER_SEC = 30 * 60;

/** "212 min together · 54% xG", "12 min together", or null when the line has no season total. */
export function unitNote(unit: LineupUnit): string | null {
  const sec = Number(unit.toi_together_sec ?? 0);
  if (!sec) return null;
  const time = `${Math.max(1, Math.round(sec / 60))} min together`;
  if (sec < MIN_TOGETHER_SEC || unit.xgoals_pct === null) return time;
  return `${time} · ${Math.round(Number(unit.xgoals_pct) * 100)}% xG`;
}

/** "Lost 2–4 at BOS (OT)", from the team's side. */
export function gameResult(game: LatestLineup["game"], abbrev: string): string {
  const home = game.home_team === abbrev;
  const where = home ? `vs ${game.away_team}` : `at ${game.home_team}`;
  const [own, other] = home ? [game.home_score, game.away_score] : [game.away_score, game.home_score];
  if (own === null || other === null) return where;
  const extra = game.last_period_type === "OT" || game.last_period_type === "SO" ? ` (${game.last_period_type})` : "";
  return `${own > other ? "Won" : "Lost"} ${own}–${other} ${where}${extra}`;
}

/** "Dec 22", from the date alone, so the reader's time zone cannot move it. */
export function gameDay(date: string): string {
  return new Date(`${date}T00:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
}

export function linesNote(from: LatestLineup["lines_from"]): string | null {
  if (from === "earlier_games") return "The NHL has not published full shift data for this game, so the lines are estimated from the team's earlier games. The players are the ones who dressed.";
  if (from === "ice_time") return "The NHL has not published shift data for this team's games, so these lines are only a guess. The players are the ones who dressed.";
  return null;
}

/** A smaller gap between two lineups is noise in the model values. */
export const MIN_GAIN = 500_000;

/** Last names two players of the lineup share (Minnesota's Folignos): they need an initial. */
export function sharedNames(players: Pick<LineupPlayer, "last_name">[]): Set<string> {
  const names = players.map((p) => p.last_name);
  return new Set(names.filter((n, i) => names.indexOf(n) !== i));
}
