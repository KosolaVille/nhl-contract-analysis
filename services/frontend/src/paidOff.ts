// Paid off: has a player's play this season been worth his season's pay? Pure, tested in paidOff.test.ts.

import type { PaidOff, PaidOffPlayer } from "./api";
import { moneyShort } from "./format";

export type Standing = "paid" | "coming" | "short";

/** Share of the season's pay earned so far; 1 = paid off. */
export const share = (p: PaidOffPlayer) => Number(p.earned) / Number(p.cap_hit);

/** Paid off, on the way there this season, or short of it at this pace. */
export function standing(p: PaidOffPlayer): Standing {
  if (p.paid) return "paid";
  return p.games_to_go === null ? "short" : "coming";
}

/** "Jan 5" from a plain date, the same in every time zone. */
export const day = (iso: string) => new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });

export const wholePct = (x: number) => `${Math.floor(x * 100 + 1e-9)}%`;

export const played = (progress: string) => `${Math.round(Number(progress) * 100)}%`;

/** One line on where he stands. */
export function line(p: PaidOffPlayer): string {
  switch (standing(p)) {
    case "paid":
      return p.paid_on ? `Paid off on ${day(p.paid_on)}` : "Already paid off";
    case "coming":
      return p.games_to_go === 1 ? "About 1 game to go" : `About ${p.games_to_go} games to go`;
    default: {
      const pace = Number(p.value) / Number(p.cap_hit);
      // A pace that would do it, but no games left to do it in.
      return pace >= 1 ? `Earned ${wholePct(share(p))}` : `On pace to earn ${wholePct(pace)}`;
    }
  }
}

/** The newest dated passes first; the bigger pay first on the same day. */
export function latest(players: PaidOffPlayer[], n: number): PaidOffPlayer[] {
  return players
    .filter((p) => p.paid && p.paid_on)
    .sort((a, b) => b.paid_on!.localeCompare(a.paid_on!) || Number(b.cap_hit) - Number(a.cap_hit))
    .slice(0, n);
}

/** Those closest to passing; the bigger pay first at the same distance. */
export function nextUp(players: PaidOffPlayer[], n: number): PaidOffPlayer[] {
  return players
    .filter((p) => standing(p) === "coming")
    .sort((a, b) => a.games_to_go! - b.games_to_go! || Number(b.cap_hit) - Number(a.cap_hit))
    .slice(0, n);
}

export interface Filter {
  position: string;
  team: string;
  standing: string;
}

export function filtered(players: PaidOffPlayer[], f: Filter): PaidOffPlayer[] {
  return players.filter((p) => {
    const group = p.position === "D" || p.position === "G" ? p.position : "F";
    return (!f.position || group === f.position) && (!f.team || p.current_team_abbrev === f.team) && (!f.standing || standing(p) === f.standing);
  });
}

/** "119 of 632 players have already earned their pay for the whole season, with 44% of it played." */
export function summary(d: PaidOff): string {
  const who = `${d.n_paid} of ${d.n_players} players ${d.n_paid === 1 ? "has" : "have"} already earned the whole season's pay`;
  return d.season_progress === null ? `${who}.` : `${who}, with ${played(d.season_progress)} of the season played.`;
}

/** What he has earned beside his pay; past the pay, "of" would read wrong. */
export function amounts(p: PaidOffPlayer): string {
  const pay = moneyShort(p.cap_hit);
  return share(p) >= 1 ? `${moneyShort(p.earned)}, against a ${pay} cap hit` : `${moneyShort(p.earned)} of his ${pay} cap hit`;
}
