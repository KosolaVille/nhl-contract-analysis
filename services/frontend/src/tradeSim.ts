// Trade simulator helpers. Pure, unit-tested in tradeSim.test.ts.
import type { TradeAssets, TradePlayer } from "./api";
import { season } from "./format";

export type Prospect = "A" | "B" | "C";
export const PROSPECT_LABEL: Record<Prospect, string> = { A: "Top prospect", B: "Good prospect", C: "Depth prospect" };
export const RETAIN = [0, 25, 50]; // % of the cap hit the old team keeps; 50 is the most the rules allow

/** One thing a team sends. keep: % of the cap hit it keeps paying. worth: the visitor's own step
 * on the value scale, when he disagrees with the estimate or there is none. */
export type Piece =
  | { kind: "player"; id: number; keep: number; worth: number | null }
  | { kind: "pick"; year: number; round: number }
  | { kind: "prospect"; grade: Prospect };

export interface Trade {
  teams: [string, string];
  sends: [Piece[], Piece[]];
}

/** "8478402k50w3", "2027.1" or "A", joined by commas. */
export function formatPieces(pieces: Piece[]): string {
  return pieces
    .map((p) => {
      if (p.kind === "pick") return `${p.year}.${p.round}`;
      if (p.kind === "prospect") return p.grade;
      return `${p.id}${p.keep ? `k${p.keep}` : ""}${p.worth !== null ? `w${p.worth}` : ""}`;
    })
    .join(",");
}

const MAX_PIECES = 12;

export function parsePieces(param: string | null): Piece[] {
  const out: Piece[] = [];
  const seen = new Set<number>();
  for (const part of (param ?? "").split(",")) {
    if (out.length === MAX_PIECES) break;
    const pick = /^(20\d\d)\.([1-7])$/.exec(part);
    const player = /^(\d{7})(?:k(\d+))?(?:w([0-8]))?$/.exec(part);
    if (pick) out.push({ kind: "pick", year: Number(pick[1]), round: Number(pick[2]) });
    else if (part === "A" || part === "B" || part === "C") out.push({ kind: "prospect", grade: part });
    else if (player && !seen.has(Number(player[1]))) {
      seen.add(Number(player[1]));
      const keep = Number(player[2] ?? 0);
      out.push({ kind: "player", id: Number(player[1]), keep: RETAIN.includes(keep) ? keep : 0, worth: player[3] ? Number(player[3]) : null });
    }
  }
  return out;
}

/** The next three drafts: the one after this season and the two after it. */
export function draftYears(seasonId: number): number[] {
  const first = seasonId % 10000;
  return [first, first + 1, first + 2];
}

export const ordinalRound = (r: number) => `${r}${["st", "nd", "rd"][r - 1] ?? "th"}`;

/** The step of the value scale these points fall on. */
export function stepOf(points: number, scale: TradeAssets["scale"]): number {
  return scale.findIndex((s) => s.below === null || points < s.below);
}

/** "about a 1st-round pick"; past the top of the scale no trade in the data goes that far. */
export function describe(points: number, scale: TradeAssets["scale"]): string {
  const top = scale[scale.length - 1];
  return points > top.points * 1.25 ? `more than ${top.label}` : `about ${scale[stepOf(points, scale)].label}`;
}

/** Points of a piece, or null when there is no estimate and the visitor has not set one. */
export function pointsOf(piece: Piece, data: TradeAssets, players: Map<number, TradePlayer>): number | null {
  if (piece.kind === "pick") return data.picks[piece.round];
  if (piece.kind === "prospect") return data.prospects[piece.grade];
  if (piece.worth !== null) return data.scale[piece.worth]?.points ?? null;
  return players.get(piece.id)?.market ?? null;
}

export interface Side {
  points: number; // of what the team sends
  unpriced: string[]; // players it sends that have no value yet
  spaceBefore: number | null;
  spaceAfter: number | null;
  payroll: number; // change in cap hits, + = more
  roster: number; // change in the number of players
  value: number; // change in this season's play, in dollars of model value
  valueKnown: boolean;
  moneyKnown: boolean; // every player moved has a cap hit on file
}

const share = (keep: number) => keep / 100;

/** Both teams' books after the trade. */
export function evaluate(trade: Trade, data: TradeAssets): [Side, Side] {
  const players = new Map(data.players.map((p) => [p.player_id, p]));
  const capHit = (p: TradePlayer | undefined) => Number(p?.cap_hit ?? data.no_contract_cap_hit);
  const side = (i: 0 | 1): Side => {
    const out = trade.sends[i];
    const into = trade.sends[1 - i];
    const men = (ps: Piece[]) => ps.filter((p) => p.kind === "player");
    const leaves = men(out).reduce((s, p) => s + capHit(players.get(p.id)) * (1 - share(p.keep)), 0);
    const arrives = men(into).reduce((s, p) => s + capHit(players.get(p.id)) * (1 - share(p.keep)), 0);
    const worth = (ps: Piece[]) => men(ps).reduce((s, p) => s + Number(players.get(p.id)?.value ?? 0), 0);
    const moved = [...men(out), ...men(into)].map((p) => players.get(p.id));
    const space = data.teams.find((t) => t.team_abbrev === trade.teams[i])?.space ?? null;
    const payroll = arrives - leaves;
    return {
      points: out.reduce((s, p) => s + (pointsOf(p, data, players) ?? 0), 0),
      unpriced: men(out).filter((p) => pointsOf(p, data, players) === null).map((p) => players.get(p.id)?.last_name ?? String(p.id)),
      spaceBefore: space === null ? null : Number(space),
      spaceAfter: space === null ? null : Number(space) - payroll,
      payroll,
      roster: men(into).length - men(out).length,
      value: worth(into) - worth(out),
      valueKnown: moved.every((p) => p?.value != null),
      moneyKnown: moved.every((p) => p?.cap_hit != null),
    };
  };
  return [side(0), side(1)];
}

/** The trade in the address. An unknown team gets a default, and a player who has changed teams
 * since the link was made drops out. */
export function readTrade(from: URLSearchParams, data: TradeAssets, teams: string[]): Trade {
  const known = (t: string | null) => (t && teams.includes(t) ? t : null);
  const b0 = known(from.get("b"));
  const a = known(from.get("a")) ?? ["PIT", "OTT"].find((t) => t !== b0)!;
  const b = b0 && b0 !== a ? b0 : ["OTT", "PIT"].find((t) => t !== a)!;
  const club = new Map(data.players.map((p) => [p.player_id, p.current_team_abbrev]));
  const own = (key: string, team: string) => parsePieces(from.get(key)).filter((p) => p.kind !== "player" || club.get(p.id) === team);
  return { teams: [a, b], sends: [own("as", a), own("bs", b)] };
}

export function writeTrade(t: Trade): URLSearchParams {
  const q = new URLSearchParams({ a: t.teams[0], b: t.teams[1] });
  (["as", "bs"] as const).forEach((key, i) => {
    if (t.sends[i].length) q.set(key, formatPieces(t.sends[i]));
  });
  return q;
}

/** A new team starts with nothing to send. */
export function changeTeam(t: Trade, i: 0 | 1, team: string): Trade {
  const teams: Trade["teams"] = [...t.teams];
  const sends: Trade["sends"] = [...t.sends];
  teams[i] = team;
  sends[i] = [];
  return { teams, sends };
}

export type CapState = "fits" | "relief" | "over" | "unknown";

/** Does the trade fit under the cap? "relief": over the cap in our data, but no worse than before. */
export function capState(s: Side): CapState {
  if (s.spaceAfter === null) return "unknown";
  if (s.spaceAfter >= 0) return "fits";
  return s.payroll <= 0 ? "relief" : "over";
}

export interface Verdict {
  winner: 0 | 1 | null; // the team that receives more, null when about even or not known
  level: "empty" | "unpriced" | "even" | "leans" | "clear";
}

// One player's price is easily off by a factor of two, so small gaps mean nothing.
const EVEN = 1.5;
const CLEAR = 2.5;

export function verdict(sides: [Side, Side], sends: Trade["sends"]): Verdict {
  if (!sends[0].length || !sends[1].length) return { winner: null, level: "empty" };
  if (sides[0].unpriced.length || sides[1].unpriced.length) return { winner: null, level: "unpriced" };
  const gets = [sides[1].points, sides[0].points];
  const ratio = Math.max(...gets) / Math.min(...gets);
  if (ratio < EVEN) return { winner: null, level: "even" };
  return { winner: gets[0] > gets[1] ? 0 : 1, level: ratio < CLEAR ? "leans" : "clear" };
}

/** Contract line of a player: "$5.4M through 2026-27, rental". */
export function contractText(p: TradePlayer, money: (v: string | null) => string): string {
  if (p.cap_hit === null || p.end_season === null) return "no contract in our data";
  return `${money(p.cap_hit)} through ${season(p.end_season)}${p.pending_ufa ? ", then a free agent" : p.extended ? ", extension signed" : ""}`;
}
