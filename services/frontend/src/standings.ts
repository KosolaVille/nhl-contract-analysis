import type { Standing } from "./api";

export interface TeamStanding extends Standing {
  divisionRank: number;
}

/** Rank teams within their division by points, then fewer games played, then goal difference. */
export function withDivisionRanks(rows: Standing[]): Map<string, TeamStanding> {
  const byDivision = new Map<string, Standing[]>();
  for (const r of rows) {
    const key = r.division ?? "";
    byDivision.set(key, [...(byDivision.get(key) ?? []), r]);
  }
  const out = new Map<string, TeamStanding>();
  for (const list of byDivision.values()) {
    const sorted = [...list].sort(
      (a, b) =>
        (b.points ?? 0) - (a.points ?? 0) ||
        (a.games_played ?? 0) - (b.games_played ?? 0) ||
        (b.goals_for ?? 0) - (b.goals_against ?? 0) - ((a.goals_for ?? 0) - (a.goals_against ?? 0)),
    );
    sorted.forEach((r, i) => out.set(r.team_abbrev, { ...r, divisionRank: i + 1 }));
  }
  return out;
}

export function ordinal(n: number): string {
  const s = ["th", "st", "nd", "rd"];
  const v = n % 100;
  return n + (s[(v - 20) % 10] ?? s[v] ?? s[0]);
}
