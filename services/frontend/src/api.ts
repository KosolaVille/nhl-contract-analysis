// Typed client for the read-only FastAPI service (/api/v1).
import { useEffect, useState } from "react";

export interface PlayerSummary {
  player_id: number;
  first_name: string;
  last_name: string;
  position: string | null;
  current_team_abbrev: string | null;
  birth_date: string | null;
  headshot_url: string | null;
}
export interface Player extends PlayerSummary {
  birth_city: string | null;
  birth_country: string | null;
  shoots_catches: string | null;
  height_cm: number | null;
  weight_kg: number | null;
}
export interface Team {
  team_abbrev: string;
  name: string;
  common_name: string | null;
  conference: string | null;
  division: string | null;
  logo_url: string | null;
}
export interface RosterPlayer extends PlayerSummary {
  sweater_number: number | null;
}
/** One place in a lineup. `slot` is where he plays here, `position` his listed one. */
export interface LineupPlayer extends PlayerSummary {
  slot: "LW" | "C" | "RW" | "LD" | "RD" | "G";
  sweater_number: number | null;
  cap_hit: string | null;
  value: string | null;
  value_estimated: boolean;
  category: string | null;
  has_page: boolean;
  toi_sec: number | null;
}
export interface LineupUnit {
  players: LineupPlayer[];
  games_together: number | null;
  toi_together_sec: string | null;
  xgoals_pct: string | null;
}
export interface Lineup {
  forwards: LineupUnit[];
  defence: LineupUnit[];
  goalies: LineupPlayer[];
  skater_value: string;
  unvalued: number;
}
export interface LatestLineup extends Lineup {
  game: {
    game_id: number;
    game_date: string;
    home_team: string;
    away_team: string;
    home_score: number | null;
    away_score: number | null;
    last_period_type: string | null;
  };
  lines_from: "shifts" | "earlier_games" | "ice_time";
}
export interface TeamLineup {
  team_abbrev: string;
  season_id: number;
  latest: LatestLineup | null;
  best: Lineup | null;
  missing: LineupPlayer[];
  best_gain: string | null;
}
/** What one player costs his team and what the model says he is worth this season. */
export interface CapValuePlayer {
  player_id: number;
  first_name: string;
  last_name: string;
  team_abbrev: string;
  position_group: "F" | "D" | "G";
  cap_hit: string;
  value: string;
  value_margin: string;
  entry_level: boolean;
  on_file: boolean;
  estimated: boolean;
}
export interface CapValue {
  season_id: number;
  players: CapValuePlayer[];
}
export interface Standing {
  team_abbrev: string;
  name: string;
  conference: string | null;
  division: string | null;
  games_played: number | null;
  wins: number | null;
  losses: number | null;
  ot_losses: number | null;
  points: number | null;
  goals_for: number | null;
  goals_against: number | null;
}
export interface SeasonRates {
  season_id: number;
  team_abbrevs: string | null;
  games_played: number | null;
  goals: number | null;
  assists: number | null;
  points: number | null;
  ev_points: number | null;
  pp_points: number | null;
  ev_points_per_60: string | null;
  pp_points_per_60: string | null;
  ev_toi_per_game_sec: string | null;
  pp_toi_per_game_sec: string | null;
  sh_toi_per_game_sec: string | null;
  corsi_pct_5v5: string | null;
  fenwick_pct_5v5: string | null;
  xgoals_pct_5v5: string | null;
}
/** A contract already signed that starts after the season shown. */
export interface Extension {
  start_season: number;
  length_years: number;
  end_season: number;
  cap_hit: string;
  expiry_status: string | null;
}
export interface CurrentContract {
  contract_id: number;
  player_id: number;
  first_name: string;
  last_name: string;
  position: string | null;
  team_abbrev: string | null;
  signing_team_abbrev: string | null;
  start_season: number;
  length_years: number;
  end_season: number;
  cap_hit: string;
  cap_hit_pct_at_signing: string | null;
  cap_hit_pct_now: string | null;
  signing_status: string;
  expiry_status: string | null;
  has_nmc: boolean;
  has_ntc: boolean;
  clause_notes: string | null;
  extension: Extension | null;
}
export interface Contract {
  contract_id: number;
  start_season: number;
  length_years: number;
  cap_hit: string;
  cap_hit_pct: string | null;
  signing_status: string;
  expiry_status: string | null;
  signing_team_abbrev: string | null;
  has_nmc: boolean;
  has_ntc: boolean;
}
export interface TeamCap {
  team_abbrev: string;
  season_id: number;
  salary_cap_upper: string | null;
  committed: string;
  space: string | null;
  contracts: CurrentContract[];
}

/** One NHL regular season for the player page's season chart (stints merged). */
export interface PlayerSeason {
  season_id: number;
  teams: string | null;
  games_played: number | null;
  goals: number | null;
  assists: number | null;
  points: number | null;
  toi_per_game_sec: string | null;
  gar: string | null;
  cap_hit: string | null;
  in_progress: boolean;
}
export interface CapOutlookSeason {
  season_id: number;
  salary_cap_upper: string | null;
  cap_projected: boolean;
  committed: string;
  space: string | null;
  n_contracts: number;
  expiring_ufa: number;
  expiring_rfa: number;
}
export interface CapOutlookPlayer {
  player_id: number;
  first_name: string;
  last_name: string;
  position: string | null;
  headshot_url: string | null;
  cap_hits: (string | null)[];
  end_season: number;
  expiry_status: string | null;
  signing_status: string;
  has_nmc: boolean;
  has_ntc: boolean;
}
export interface CapOutlook {
  team_abbrev: string;
  cap_growth: number;
  seasons: CapOutlookSeason[];
  players: CapOutlookPlayer[];
}

export type Category = "Bargain" | "Good value" | "Fair" | "Overpay" | "Dead money";
export interface ContractValueRow {
  contract_id: number;
  player_id: number;
  first_name: string;
  last_name: string;
  position: string | null;
  position_group: "F" | "D" | "G";
  team_abbrev: string | null;
  headshot_url: string | null;
  signing_status: string;
  start_season: number;
  length_years: number;
  end_season: number;
  cap_hit: string;
  value: string;
  value_low: string;
  value_high: string;
  surplus: string;
  category: Category;
  projected_gar: string;
  extension: Extension | null;
}
export interface BreakEvenYear {
  season_id: number;
  cap: string;
  breakeven_gar: string;
  expected_gar: string;
  required: Record<string, number>;
  expected: Record<string, number>;
}
/** One value view of a contract, per season over `seasons`: "season" = this season's own
 * play at its pace; "to_date" = the seasons played under the contract, as they happened. */
export interface ViewValue {
  view: "season" | "contract" | "to_date";
  cap_hit: string;
  gar: string;
  gar_low: string;
  gar_high: string;
  value: string;
  value_low: string;
  value_high: string;
  surplus: string;
  category: Category;
  seasons: string;
  toi_sec: string | null;
  factors: [string, number][];
}
export interface PlayerValue {
  player_id: number;
  season_id: number | null;
  status: "valued" | "goalie" | "no_contract" | "no_history";
  /** F, D or G when valued (goalies: goals saved above replacement). */
  position_group?: "F" | "D" | "G" | null;
  contract_id: number | null;
  signing_status: string | null;
  cap_hit: string | null;
  projected_gar: string | null;
  gar_low: string | null;
  gar_high: string | null;
  value: string | null;
  value_low: string | null;
  value_high: string | null;
  surplus: string | null;
  category: Category | null;
  market_estimate: string | null;
  rfa_saving: string | null;
  factors: [string, number][];
  payback_season: number | null;
  success_pct: string | null;
  n_comparables: number | null;
  breakeven: BreakEvenYear[];
  built_at: string | null;
  realized_gar: string | null;
  /** The same season's GAR before finishing and penalty luck is evened out (as in the season chart). */
  realized_gar_raw: string | null;
  realized_toi_sec: string | null;
  season_progress: string | null;
  games_played: number | null;
  /** Missing "season" = the player has played too little this season ("Too early"). */
  views: Partial<Record<ViewValue["view"], ViewValue>>;
}
export interface TeamGrade {
  team_abbrev: string;
  name: string;
  grade: string;
  rank: number;
  total_surplus: string;
  n_valued: number;
  n_estimated: number;
  n_unvalued: number;
  bargains: number;
  good_value: number;
  fair: number;
  overpays: number;
  dead_money: number;
  best_player_id: number | null;
  best_name: string | null;
  best_surplus: string | null;
  worst_player_id: number | null;
  worst_name: string | null;
  worst_surplus: string | null;
}
export interface ModelInfo {
  season_id: number;
  built_at: string;
  n_market_contracts: number;
  n_valued: number;
  price_pct: string;
}

/** Contract talks reported by the press, already taken into account in the likely numbers. */
export interface ReportedTalks {
  refused: string; // the most he has turned down, a season
  asked: string | null;
  years: number | null;
  as_of: string;
  sources: { publisher: string; url: string }[];
  model_aav: string; // the likely deal without these reports
  model_term: number;
}

/** Upcoming RFA/UFA (Ville 2026-12-11): the contract he deserves vs the one he will likely get. */
export interface NextContractRow {
  player_id: number;
  first_name: string;
  last_name: string;
  position: string | null;
  position_group: "F" | "D" | "G";
  team_abbrev: string | null;
  headshot_url: string | null;
  fa_status: "RFA" | "UFA";
  age: string | null;
  current_cap_hit: string;
  deserved_aav: string;
  deserved_term: number;
  likely_aav: string | null; // null until the comparables pass the test
  likely_term: number | null;
  gap: string | null; // deserved - likely
  likely_low: string | null; // half of such deals end up between low and high; null for goalies
  likely_high: string | null;
  // The likely deal if he stays, and with a new team (RFA: an offer sheet, null if he is not worth one).
  likely_stay_aav: string | null;
  likely_stay_term: number | null;
  likely_new_aav: string | null;
  likely_new_term: number | null;
  likely_reported: ReportedTalks | null;
  extended: boolean;
  nhl_games: number | null; // goalies only: games the numbers stand on
}
/** How much a goalie's numbers stand on; about half of such goalies end up between low and high. */
export interface GoalieBasis {
  games: number;
  signal: number; // the weight his own results get; the rest goes to the league average
  low: string;
  high: string;
}
export interface NextContractComparable {
  player_id: number;
  name: string | null;
  signing_season: number;
  status: string;
  age: number;
  cap_hit: string;
  cap_pct: number;
  aav_now: string;
  term: number;
  points_per82: number;
  toi_per_game: number;
  similarity: number;
}
export interface PlayerNextContract extends NextContractRow {
  season_id: number;
  likely_status: "public" | "experimental" | "none";
  likely_cap_pct: number | null;
  rfa_discount: string | null;
  deserved_star: string; // superstar premium within deserved_aav, "0" for almost everyone
  deserved_by_term: { term: number; aav: string }[];
  likely_by_term: { term: number; aav: string }[]; // empty for goalies
  deserved_years: { season_id: number; cap: string; gar: number; value: string }[];
  comparables: NextContractComparable[];
  n_comparables: number;
  extension: { contract_id: number; cap_hit: string; term: number; cap_pct: number } | null;
  goalie_basis: GoalieBasis | null;
}

/** A player named in trade reports (rumours), with our own numbers on him. */
interface TradeBoardRow extends PlayerSummary {
  team: string; // his team when the report was written
  stance: "shopping" | "listening" | "mentioned" | "resisting";
  linked: string[];
  note: string;
  asking_price: string | null;
  clause: string | null;
  as_of: string;
  sources: { publisher: string; url: string }[];
  games_played: number | null;
  points: number | null;
  save_pct: string | null;
  cap_hit: string | null;
  end_season: number | null;
  expiry_status: string | null;
  extension: Extension | null;
  value: string | null;
  surplus: string | null;
  category: Category | null;
}
export interface TradePrice {
  low: string; // "a 3rd-round pick"
  high: string;
  dear_contract: boolean;
  similar: { player: string; season: string; to_team: string; received: string }[];
}
export interface TeamFit {
  team_abbrev: string;
  room: "full" | "retained" | "unknown";
  rank: number; // league rank at his position, 1 = strongest
  playoff_share: number;
}
export interface TradeCandidate extends TradeBoardRow {
  pending_ufa: boolean;
  playoff_share: number;
  likelihood: number; // %, traded by the deadline
  price: TradePrice | null;
  fits: TeamFit[];
}
/** A player as a trade piece. */
export interface TradePlayer extends PlayerSummary {
  cap_hit: string | null;
  end_season: number | null;
  pending_ufa: boolean;
  extended: boolean;
  has_nmc: boolean;
  value: string | null;
  market: number | null; // on the scale of TradeAssets.picks
  dear_contract: boolean;
}
export interface TradeAssets {
  season_id: number;
  no_contract_cap_hit: number;
  picks: Record<number, number>;
  prospects: Record<"A" | "B" | "C", number>;
  scale: { label: string; points: number; below: number | null }[];
  teams: { team_abbrev: string; space: string | null }[];
  players: TradePlayer[];
}
export interface SettledCandidate extends TradeBoardRow {
  outcome: "traded" | "extended";
}
export interface TradeBoard {
  season_id: number;
  deadline: string;
  updated: string;
  players: TradeCandidate[];
  settled: SettledCandidate[];
}

/** A signed deal and what the model would have said, knowing only deals signed in earlier months. */
export interface TestedDeal {
  player_id: number;
  first_name: string;
  last_name: string;
  position: string | null;
  current_team_abbrev: string | null;
  headshot_url: string | null;
  contract_id: number;
  position_group: string;
  fa_status: string;
  signed: string;
  term: number;
  cap_hit: string;
  /** Cap hit, plus most of the performance bonuses when the deal has them. */
  paid: string;
  predicted: string;
  predicted_term: number;
  predicted_known_term: string;
  simple_guess: string;
}
export interface RangeTest {
  player_type: "skater" | "goalie";
  tested_season: number;
  n: number;
  within50: number;
  within90: number;
  below90: number;
}
export interface PublishedForecast {
  player_id: number;
  first_name: string;
  last_name: string;
  position: string | null;
  current_team_abbrev: string | null;
  headshot_url: string | null;
  contract_id: number;
  forecast_on: string;
  signed: string;
  term: number;
  cap_hit: string;
  paid: string;
  likely_aav: string;
  likely_term: number | null;
  /** The forecast took reported contract talks into account. */
  reported: boolean;
}
export interface Accuracy {
  season_id: number;
  built_at: string;
  in_use: boolean;
  deals: TestedDeal[];
  ranges: RangeTest[];
  goalies: { n_deals: number; mae_guess: number; mae_status: number; cap: string } | null;
  published_since: string | null;
  published: PublishedForecast[];
}

/** A contract whose value moved because of games played. */
export interface Mover {
  contract_id: number;
  player_id: number;
  first_name: string;
  last_name: string;
  position: string | null;
  current_team_abbrev: string | null;
  headshot_url: string | null;
  cap_hit: string;
  /** Now, whole-contract view, a season. */
  value: string;
  surplus: string;
  category: Category;
  /** Dollars a season. */
  change: string;
  /** Null: no boxscores for those days. */
  games: number | null;
  team_games: number | null;
  toi_per_game_sec: number | null;
  /** Parts of his game, change in goals over the season. */
  reasons: [string, number][];
}
export interface Movers {
  season_id: number;
  /** The first run compared; null: nothing to compare yet. */
  since: string | null;
  until: string | null;
  /** Days of games counted. */
  nights: number;
  /** Runs in the week left out because the model or its contracts changed. */
  left_out: number;
  risers: Mover[];
  fallers: Mover[];
}

/** Beat the model: the day's deals, answers included. */
export interface QuizDeal {
  contract_id: number;
  player_id: number;
  first_name: string;
  last_name: string;
  position: string | null;
  current_team_abbrev: string | null;
  birth_date: string | null;
  headshot_url: string | null;
  signed: string;
  start_season: number;
  term: number;
  fa_status: "UFA" | "RFA";
  signing_team_abbrev: string | null;
  /** In the deal's first season. */
  salary_cap: string | null;
  /** The last two full ones before he signed, newest first. */
  seasons: { season_id: number; games_played: number; goals: number | null; assists: number | null; points: number | null; toi_per_game_sec: number | null }[];
  cap_hit: string;
  model_guess: string;
}
export interface Quiz {
  day: string;
  /** 1 on the first day. */
  number: number;
  first_day: string;
  today: string;
  deals: QuizDeal[];
}

/** How much of this season's pay a player's own play has been worth so far. */
export interface PaidOffPlayer {
  contract_id: number;
  player_id: number;
  first_name: string;
  last_name: string;
  position: string | null;
  current_team_abbrev: string | null;
  headshot_url: string | null;
  cap_hit: string;
  /** A full season at this season's pace. */
  value: string;
  earned: string;
  paid: boolean;
  /** The day of games that did it; null: not known. */
  paid_on: string | null;
  /** Roughly, at this pace; null: paid, or not this season. */
  games_to_go: number | null;
}
export interface PaidOff {
  season_id: number;
  season_progress: string | null;
  /** The newest day of games counted; null: no model runs yet. */
  as_of: string | null;
  /** Passes before this day have no date. */
  tracked_since: string | null;
  n_players: number;
  n_paid: number;
  players: PaidOffPlayer[];
}

/** Regular-season NHL totals: skaters fill the skater fields, goalies the goalie fields. */
export interface CardStats {
  games_played: number | null;
  goals: number | null;
  assists: number | null;
  points: number | null;
  plus_minus: number | null;
  toi_per_game_sec: string | null;
  points_per_60: string | null;
  wins: number | null;
  shutouts: number | null;
  save_pct: string | null;
  goals_against_avg: string | null;
}
export interface PlayerCard extends PlayerSummary {
  sweater_number: number | null;
  season_id: number;
  season: CardStats;
  career: CardStats;
  cap_hit: string | null;
  end_season: number | null;
  signing_status: string | null;
  expiry_status: string | null;
  value: string | null;
  surplus: string | null;
  category: Category | null;
  extension: Extension | null;
  /** The card photo: "action" (NHL), "commons" (credited below) or null: use the headshot. */
  image_kind: "action" | "commons" | null;
  image_url: string | null;
  image_author: string | null;
  image_license: string | null;
  image_page_url: string | null;
}

export interface GameForecast {
  game_id: number;
  season_id: number;
  game_date: string;
  start_time_utc: string | null;
  home_team: string;
  away_team: string;
  home_score: number | null;
  away_score: number | null;
  game_state: string | null;
  last_period_type: string | null;
  home_win: number;
  built_at: string;
}

export interface GameForecasts {
  games: GameForecast[];
  /** Forecasts of this season's finished games, and how often the favourite won. */
  record: { games: number; favourite_won: number };
}

interface ForecastPerson {
  player_id: number;
  first_name: string;
  last_name: string;
  headshot_url: string | null;
  cap_hit: string | null;
  value: string | null;
}

export interface ForecastSkater extends ForecastPerson {
  position: string;
  group: "F" | "D";
  seconds: number;
  gar60: number;
  plays: boolean;
}

export interface ForecastGoalie extends ForecastPerson {
  rate: number;
}

export interface ForecastSide {
  team: string;
  base: number;
  starter: number | null;
  skaters: ForecastSkater[];
  goalies: ForecastGoalie[];
}

/** Log-odds of a home win = ice + form + rest + what the players add (gameForecast.ts). */
export interface GameForecastDetail extends GameForecast {
  home: ForecastSide;
  away: ForecastSide;
  coef: { lineup: number; lineup_change: number; goalie: number };
  ice: number;
  form: number;
  rest: number;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** There is no such thing at this address (or the address is malformed): not a failure to retry. */
export const isMissing = (error?: Error) => error instanceof ApiError && (error.status === 404 || error.status === 422);

export async function getJson<T>(path: string, params?: Record<string, string | number | boolean | undefined>): Promise<T> {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params ?? {})) if (v !== undefined && v !== "") qs.set(k, String(v));
  const url = `/api/v1${path}${qs.size ? `?${qs}` : ""}`;
  const res = await fetch(url);
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText} for ${url}`);
  return (await res.json()) as T;
}

const cache = new Map<string, Promise<unknown>>();

/** Like getJson, but shares one request per path for the page's lifetime (teams, standings). */
export function getCached<T>(path: string): Promise<T> {
  let hit = cache.get(path);
  if (!hit) {
    hit = getJson<T>(path).catch((e) => {
      cache.delete(path);
      throw e;
    });
    cache.set(path, hit);
  }
  return hit as Promise<T>;
}

/** Fetch on mount and whenever `key` changes. */
export function useApi<T>(key: string | null, fetcher: () => Promise<T>) {
  const [state, setState] = useState<{ data?: T; error?: Error; loading: boolean }>({ loading: key !== null });
  useEffect(() => {
    if (key === null) return;
    let alive = true;
    setState((s) => ({ ...s, loading: true }));
    fetcher().then(
      (data) => alive && setState({ data, loading: false }),
      (error: Error) => alive && setState({ error, loading: false }),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return state;
}

/** The rest of the season, for playing it on with a trade; see playoffOdds.ts. */
export interface OutlookSkater {
  player_id: number;
  position: "F" | "D";
  seconds: number;
  gar60: number;
  plays: boolean;
}
export interface OutlookGoalie {
  player_id: number;
  rate: number;
  starts: number;
}
export interface OutlookTeam {
  team: string;
  conference: string;
  division: string;
  points: number;
  reg_wins: number;
  row: number;
  strength: number;
  skaters: OutlookSkater[];
  goalies: OutlookGoalie[];
}
export interface SeasonOutlook {
  season_id: number;
  built_at: string;
  teams: OutlookTeam[];
  games: [number, number, number][];
  coef: { lineup: number; goalie: number };
  chances: { past_regulation: number; overtime_slope: number; shootout: number };
  spread: number;
  error: { effect: number; goalie_effect: number; skater: number; goalie: number };
}
