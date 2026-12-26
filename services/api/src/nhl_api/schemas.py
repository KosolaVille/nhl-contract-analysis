from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel


class Health(BaseModel):
    status: str
    database: bool
    latest_ingest: datetime | None = None


class Team(BaseModel):
    team_abbrev: str
    nhl_team_id: int | None
    name: str
    common_name: str | None
    conference: str | None
    division: str | None
    logo_url: str | None


class Standing(BaseModel):
    snapshot_date: date
    team_abbrev: str
    name: str
    conference: str | None
    division: str | None
    games_played: int | None
    wins: int | None
    losses: int | None
    ot_losses: int | None
    points: int | None
    goals_for: int | None
    goals_against: int | None


class PlayerSummary(BaseModel):
    player_id: int
    first_name: str
    last_name: str
    position: str | None
    current_team_abbrev: str | None
    birth_date: date | None
    headshot_url: str | None


class RosterPlayer(PlayerSummary):
    sweater_number: int | None
    last_seen_at: datetime


class Player(PlayerSummary):
    birth_city: str | None
    birth_country: str | None
    shoots_catches: str | None
    height_cm: int | None
    weight_kg: int | None
    is_active: bool | None
    updated_at: datetime


class SkaterSeason(BaseModel):
    season_id: int
    game_type: int
    league: str
    team_name: str | None
    games_played: int | None
    goals: int | None
    assists: int | None
    points: int | None
    plus_minus: int | None
    shots: int | None
    toi_per_game_sec: int | None
    points_per_60: Decimal | None = None


class GoalieSeason(BaseModel):
    season_id: int
    game_type: int
    league: str
    team_name: str | None
    games_played: int | None
    wins: int | None
    losses: int | None
    ot_losses: int | None
    goals_against_avg: Decimal | None
    save_pct: Decimal | None
    shutouts: int | None


class PlayerStats(BaseModel):
    player_id: int
    skater: list[SkaterSeason]
    goalie: list[GoalieSeason]


class Game(BaseModel):
    game_id: int
    season_id: int
    game_type: int
    game_date: date
    start_time_utc: datetime | None
    home_team: str
    away_team: str
    home_score: int | None
    away_score: int | None
    game_state: str | None
    last_period_type: str | None


class GameForecast(Game):
    home_win: float  # overtime and shootout wins included
    built_at: datetime


class ForecastRecord(BaseModel):
    """How the forecasts saved before this season's games turned out."""

    games: int
    favourite_won: int


class GameForecasts(BaseModel):
    games: list[GameForecast]
    record: ForecastRecord


class ForecastSkater(BaseModel):
    player_id: int
    first_name: str
    last_name: str
    position: str
    headshot_url: str | None
    cap_hit: Decimal | None
    value: Decimal | None  # what the contract model says he is worth
    group: Literal["F", "D"]
    seconds: float  # ice time he usually gets
    gar60: float  # goals above replacement per hour, seasons before this one
    plays: bool


class ForecastGoalie(BaseModel):
    player_id: int
    first_name: str
    last_name: str
    headshot_url: str | None
    cap_hit: Decimal | None
    value: Decimal | None
    rate: float  # goals saved above expected per expected goal


class ForecastSide(BaseModel):
    team: str
    base: float  # the lineup this team has usually had, goals above replacement per game
    starter: int | None
    skaters: list[ForecastSkater]
    goalies: list[ForecastGoalie]


class ForecastCoef(BaseModel):
    lineup: float
    lineup_change: float
    goalie: float


class GameForecastDetail(GameForecast):
    """Everything the page needs to redo the sum when a visitor changes a lineup:
    log-odds of a home win = ice + form + rest + what the players add."""

    home: ForecastSide
    away: ForecastSide
    coef: ForecastCoef
    ice: float
    form: float
    rest: float


class IngestRun(BaseModel):
    run_id: int
    job: str
    started_at: datetime
    finished_at: datetime | None
    status: str
    stats: dict


class Contract(BaseModel):
    contract_id: int
    player_id: int
    signing_team_abbrev: str | None
    start_season: int
    length_years: int
    cap_hit: Decimal
    cap_hit_pct: Decimal | None
    signing_status: str
    expiry_status: str | None
    has_nmc: bool
    has_ntc: bool
    status: str


class SeasonRates(BaseModel):
    season_id: int
    team_abbrevs: str | None
    games_played: int | None
    goals: int | None
    assists: int | None
    points: int | None
    ev_points: int | None
    pp_points: int | None
    ev_points_per_60: Decimal | None
    pp_points_per_60: Decimal | None
    ev_toi_per_game_sec: Decimal | None
    pp_toi_per_game_sec: Decimal | None
    sh_toi_per_game_sec: Decimal | None
    corsi_pct_5v5: Decimal | None
    fenwick_pct_5v5: Decimal | None
    xgoals_pct_5v5: Decimal | None


class Extension(BaseModel):
    """A contract already signed that starts after the season shown."""

    start_season: int
    length_years: int
    end_season: int
    cap_hit: Decimal
    expiry_status: str | None


class CurrentContract(BaseModel):
    contract_id: int
    player_id: int
    first_name: str
    last_name: str
    position: str | None
    team_abbrev: str | None
    signing_team_abbrev: str | None
    start_season: int
    length_years: int
    end_season: int
    cap_hit: Decimal
    cap_hit_pct_at_signing: Decimal | None
    cap_hit_pct_now: Decimal | None
    signing_status: str
    expiry_status: str | None
    has_nmc: bool
    has_ntc: bool
    clause_notes: str | None
    extension: Extension | None = None


class PlayerSeason(BaseModel):
    """One NHL regular season for the player page's season chart."""

    season_id: int
    teams: str | None
    games_played: int | None
    goals: int | None
    assists: int | None
    points: int | None
    toi_per_game_sec: Decimal | None
    gar: Decimal | None  # goals above replacement (model.skater_gar), None before the model
    cap_hit: Decimal | None  # contract in force that season, if one is on file
    in_progress: bool  # the season under way: totals so far


class CapOutlookSeason(BaseModel):
    season_id: int
    salary_cap_upper: Decimal | None
    cap_projected: bool  # not announced yet: last announced cap grown by cap_growth a year
    committed: Decimal
    space: Decimal | None
    n_contracts: int
    expiring_ufa: int  # deals whose last season this is
    expiring_rfa: int


class CapOutlookPlayer(BaseModel):
    player_id: int
    first_name: str
    last_name: str
    position: str | None
    headshot_url: str | None
    cap_hits: list[Decimal | None]  # one per season in CapOutlook.seasons
    end_season: int  # last season under contract (signed extensions included)
    expiry_status: str | None
    signing_status: str
    has_nmc: bool
    has_ntc: bool


class CapOutlook(BaseModel):
    team_abbrev: str
    cap_growth: float
    seasons: list[CapOutlookSeason]
    players: list[CapOutlookPlayer]


class TeamCap(BaseModel):
    team_abbrev: str
    season_id: int
    salary_cap_upper: Decimal | None
    committed: Decimal
    space: Decimal | None
    contracts: list[CurrentContract]


class ContractValueRow(BaseModel):
    """One contract's model valuation for a season (list view)."""

    contract_id: int
    player_id: int
    first_name: str
    last_name: str
    position: str | None
    position_group: str  # F, D or G
    team_abbrev: str | None
    headshot_url: str | None = None
    signing_status: str
    start_season: int
    length_years: int
    end_season: int
    cap_hit: Decimal
    value: Decimal
    value_low: Decimal
    value_high: Decimal
    surplus: Decimal
    category: str
    projected_gar: Decimal
    extension: Extension | None = None


class CardStats(BaseModel):
    """Regular-season NHL totals over one season or a career. Skaters fill the skater fields,
    goalies the goalie fields; the others stay null."""

    games_played: int | None = None
    goals: int | None = None
    assists: int | None = None
    points: int | None = None
    plus_minus: int | None = None
    toi_per_game_sec: Decimal | None = None
    points_per_60: Decimal | None = None
    wins: int | None = None
    shutouts: int | None = None
    save_pct: Decimal | None = None
    goals_against_avg: Decimal | None = None


class PlayerCard(PlayerSummary):
    """Everything a player card and the comparison page show, in one row per player."""

    sweater_number: int | None
    season_id: int
    season: CardStats
    career: CardStats
    cap_hit: Decimal | None
    end_season: int | None
    signing_status: str | None
    expiry_status: str | None
    value: Decimal | None
    surplus: Decimal | None
    category: str | None
    extension: Extension | None = None
    image_kind: str | None = None  # "action" (NHL), "commons" (credited) or none: headshot
    image_url: str | None = None
    image_author: str | None = None
    image_license: str | None = None
    image_page_url: str | None = None


class ViewValue(BaseModel):
    """One value view of a contract (Ville 2026-12-10), per season over `seasons`:
    "season" = this season's own play at its pace (absent while too early);
    "to_date" = the seasons played under the contract (absent if it began this season);
    "contract" = the whole contract, played seasons plus the projected rest."""

    view: str
    cap_hit: Decimal  # per season
    gar: Decimal  # per season
    gar_low: Decimal
    gar_high: Decimal
    value: Decimal
    value_low: Decimal
    value_high: Decimal
    surplus: Decimal
    category: str
    seasons: Decimal
    toi_sec: Decimal | None = None
    factors: list[tuple[str, float]] = []


class BreakEvenYear(BaseModel):
    season_id: int
    cap: Decimal
    breakeven_gar: Decimal
    expected_gar: Decimal
    required: dict[str, float]
    expected: dict[str, float]


class PlayerValue(BaseModel):
    """Model valuation for a player's current contract, or why there is none."""

    player_id: int
    season_id: int | None
    status: str  # valued | goalie (not valued) | no_contract | no_history
    position_group: str | None = None  # F, D or G when valued
    contract_id: int | None = None
    signing_status: str | None = None
    cap_hit: Decimal | None = None
    projected_gar: Decimal | None = None
    gar_low: Decimal | None = None
    gar_high: Decimal | None = None
    value: Decimal | None = None
    value_low: Decimal | None = None
    value_high: Decimal | None = None
    surplus: Decimal | None = None
    category: str | None = None
    market_estimate: Decimal | None = None  # what the fit expects this deal to cost
    rfa_saving: Decimal | None = None
    factors: list[tuple[str, float]] = []
    payback_season: int | None = None
    success_pct: Decimal | None = None
    n_comparables: int | None = None
    breakeven: list[BreakEvenYear] = []
    built_at: datetime | None = None
    # This season so far (Q3): GAR earned, ice time and games, and the league's progress.
    realized_gar: Decimal | None = None
    # The same season's GAR before finishing and penalty luck is evened out (season chart).
    realized_gar_raw: Decimal | None = None
    realized_toi_sec: Decimal | None = None
    season_progress: Decimal | None = None
    games_played: int | None = None
    # Value views by name ("season"); a view missing here is too early or not built yet.
    views: dict[str, ViewValue] = {}


class ModelInfo(BaseModel):
    season_id: int
    built_at: datetime
    n_market_contracts: int
    n_valued: int
    price_pct: Decimal


class TeamGrade(BaseModel):
    """A team's contracts graded against the league by total surplus (Q5)."""

    team_abbrev: str
    name: str
    grade: str  # A-F
    rank: int  # 1 = most surplus
    total_surplus: Decimal  # the estimated players included
    n_valued: int
    n_estimated: int  # on the roster without a contract on file: assumed cap hit, rough value
    n_unvalued: int  # approved contracts in force the model could not value
    bargains: int
    good_value: int = 0
    fair: int
    overpays: int
    dead_money: int
    best_player_id: int | None = None
    best_name: str | None = None
    best_surplus: Decimal | None = None
    worst_player_id: int | None = None
    worst_name: str | None = None
    worst_surplus: Decimal | None = None


class NextContractComparable(BaseModel):
    """A signed deal the likely contract is based on (Q5)."""

    player_id: int
    name: str | None = None
    signing_season: int
    status: str
    age: float
    cap_hit: Decimal
    cap_pct: float
    aav_now: Decimal  # the same cap share at next season's cap
    term: int
    points_per82: float
    toi_per_game: float
    similarity: float


class NextContractTerm(BaseModel):
    term: int
    aav: Decimal


class NextContractYear(BaseModel):
    season_id: int
    cap: Decimal
    gar: float
    value: Decimal


class NextContractExtension(BaseModel):
    contract_id: int
    cap_hit: Decimal
    term: int
    cap_pct: float


class TalksSource(BaseModel):
    publisher: str
    url: str


class ReportedTalks(BaseModel):
    """What the press has reported of a player's contract talks (Ville, 2026-12-25)."""

    refused: Decimal  # the most he has turned down, a season
    asked: Decimal | None = None
    years: int | None = None
    as_of: date
    sources: list[TalksSource] = []
    model_aav: Decimal  # the likely deal without these reports
    model_term: int


class NextContractRow(BaseModel):
    """An upcoming RFA or UFA (Ville 2026-12-11): deserved vs likely next contract."""

    player_id: int
    first_name: str
    last_name: str
    position: str | None
    position_group: str
    team_abbrev: str | None
    headshot_url: str | None = None
    fa_status: str  # RFA | UFA
    age: Decimal | None
    current_cap_hit: Decimal
    deserved_aav: Decimal
    deserved_term: int
    likely_aav: Decimal | None = None  # None while the comparables have not passed Q7
    likely_term: int | None = None
    gap: Decimal | None = None  # deserved - likely
    # Half of such deals end up between these (2026-12-25); None for goalies.
    likely_low: Decimal | None = None
    likely_high: Decimal | None = None
    # The likely deal if he stays with his team and if he leaves: a new team's offer to a UFA,
    # an offer sheet to an RFA (None when he is not worth one). None for goalies.
    likely_stay_aav: Decimal | None = None
    likely_stay_term: int | None = None
    likely_new_aav: Decimal | None = None
    likely_new_term: int | None = None
    likely_reported: ReportedTalks | None = None  # already in the likely numbers
    extended: bool = False
    nhl_games: int | None = None  # goalies: games the numbers stand on


class NextContractTest(BaseModel):
    """Q7: leave-one-out error of the comparables vs the market fit, share of the cap."""

    season_id: int
    n_deals: int
    mae_comparables: float
    mae_market: float
    passed: bool
    built_at: datetime


class GoalieBasis(BaseModel):
    """What a goalie's deserved contract stands on (2026-12-22)."""

    games: int
    signal: float  # the weight his own results get; the rest goes to the league average
    low: Decimal  # about half of such goalies end up worth between low and high
    high: Decimal


class TradeBoardRow(PlayerSummary):
    """A player named in trade reports: the reports, and our own numbers on him."""

    team: str  # his team when the report was written
    stance: str  # shopping | listening | mentioned | resisting
    linked: list[str] = []  # teams named as interested or as a fit
    note: str
    asking_price: str | None = None  # only when reported
    clause: str | None = None  # as reported, not from the contract record
    as_of: date
    sources: list[TalksSource] = []
    games_played: int | None = None
    points: int | None = None
    save_pct: Decimal | None = None
    cap_hit: Decimal | None = None
    end_season: int | None = None
    expiry_status: str | None = None
    extension: Extension | None = None
    value: Decimal | None = None  # this season's projection
    surplus: Decimal | None = None
    category: str | None = None


class PastTrade(BaseModel):
    player: str
    season: str  # "2023-24"
    to_team: str
    received: str


class TradePrice(BaseModel):
    """Estimated return, from past deadline trades (nhl_api/trade_price.py)."""

    low: str
    high: str
    dear_contract: bool = False  # costs clearly more than he is worth; never set for rentals
    similar: list[PastTrade] = []


class TeamFit(BaseModel):
    """A team our own numbers suggest; the reported ones are in TradeBoardRow.linked."""

    team_abbrev: str
    room: str  # full | retained (fits if half the salary is kept) | unknown
    rank: int  # league rank at his position, 1 = strongest
    playoff_share: float


class TradeCandidate(TradeBoardRow):
    pending_ufa: bool
    playoff_share: float  # 0 = well out of the playoffs, 1 = well in
    likelihood: int  # %, traded by the deadline, to the nearest 5
    price: TradePrice | None = None  # skaters with enough games
    fits: list[TeamFit] = []


class SettledCandidate(TradeBoardRow):
    outcome: str  # traded | extended


class TradeBoard(BaseModel):
    season_id: int
    deadline: date
    updated: date
    players: list[TradeCandidate] = []
    settled: list[SettledCandidate] = []


class TradeAsset(PlayerSummary):
    """A player as a trade piece. market: estimated return on the scale of TradeAssets.picks."""

    cap_hit: Decimal | None = None
    end_season: int | None = None
    pending_ufa: bool = False  # False when he has already signed an extension
    extended: bool = False
    has_nmc: bool = False
    value: Decimal | None = None  # this season's projection
    market: float | None = None  # None: too few games or no contract on file
    dear_contract: bool = False


class TradeTeam(BaseModel):
    team_abbrev: str
    space: Decimal | None = None  # cap room now; 0.9M assumed per player without a contract


class TradeScaleStep(BaseModel):
    label: str
    points: int
    below: int | None  # the step covers totals under this; None for the last one


class TradeAssets(BaseModel):
    """Everything the trade simulator needs."""

    season_id: int
    no_contract_cap_hit: int  # assumed cap hit of a player without a contract on file
    picks: dict[int, int]  # round -> points
    prospects: dict[str, int]  # A (about a 1st), B (a 2nd), C (a 4th) -> points
    scale: list[TradeScaleStep]
    teams: list[TradeTeam]
    players: list[TradeAsset]


class OutlookSkater(BaseModel):
    player_id: int
    position: Literal["F", "D"]
    seconds: float  # ice time he usually gets
    gar60: float  # goals above replacement per hour, seasons before this one
    plays: bool


class OutlookGoalie(BaseModel):
    player_id: int
    rate: float  # goals saved above expected per expected goal
    starts: int  # of the team's last ten


class OutlookTeam(BaseModel):
    team: str
    conference: str
    division: str
    points: int
    reg_wins: int
    row: int  # regulation and overtime wins
    strength: float  # log-odds, before any trade
    skaters: list[OutlookSkater]
    goalies: list[OutlookGoalie]


class OutlookCoef(BaseModel):
    lineup: float  # log-odds per goal above replacement per game
    goalie: float


class OutlookChances(BaseModel):
    """How a game ends, given the home team's chance to win it."""

    past_regulation: float
    overtime_slope: float
    shootout: float


class OutlookError(BaseModel):
    """Standard errors behind the range shown for a trade."""

    effect: float  # of the weight of lineups, as a share of it
    goalie_effect: float  # the same for goalies
    skater: float  # GAR per hour
    goalie: float  # rate


class SeasonOutlook(BaseModel):
    """What the browser needs to play the rest of the season."""

    season_id: int
    built_at: datetime
    teams: list[OutlookTeam]
    games: list[tuple[int, int, float]]  # home and away as places in teams, home ice and rest
    coef: OutlookCoef
    chances: OutlookChances
    spread: float  # sd of a team around its strength, log-odds
    error: OutlookError


class PlayerNextContract(NextContractRow):
    """The player-page card (Q2-Q6, Q8)."""

    season_id: int
    likely_status: str  # public | experimental | none
    likely_cap_pct: float | None = None
    rfa_discount: Decimal | None = None  # RFA only: deserved - likely
    deserved_star: Decimal = Decimal(0)  # superstar premium within deserved_aav
    deserved_by_term: list[NextContractTerm] = []
    likely_by_term: list[NextContractTerm] = []  # empty for goalies
    deserved_years: list[NextContractYear] = []
    comparables: list[NextContractComparable] = []
    n_comparables: int = 0
    extension: NextContractExtension | None = None
    goalie_basis: GoalieBasis | None = None


class PredictedDeal(PlayerSummary):
    """A signed deal and what the model would have said, knowing only earlier deals."""

    contract_id: int
    position_group: str
    fa_status: str  # RFA | UFA
    signed: date
    term: int
    cap_hit: Decimal
    paid: Decimal  # what the prediction is judged on: cap hit + bonuses counted as pay
    predicted: Decimal
    predicted_term: int
    predicted_known_term: Decimal  # given the length he really signed for
    simple_guess: Decimal  # average of the ten most similar earlier deals


class RangeTest(BaseModel):
    """How often players' seasons landed inside the range shown before them, in dollars."""

    player_type: str  # skater | goalie
    tested_season: int
    n: int
    within50: float
    within90: float
    below90: float


class GoalieDealTest(BaseModel):
    """Leave-one-out error of the goalies' likely contract, share of the cap."""

    n_deals: int
    mae_guess: float
    mae_status: float  # the average RFA or UFA goalie deal
    cap: Decimal  # of the valued season, to read the shares as dollars


class PublishedForecast(PlayerSummary):
    """A likely contract the site showed before the player signed, and what he signed for."""

    contract_id: int
    forecast_on: date
    signed: date
    term: int
    cap_hit: Decimal
    paid: Decimal  # cap hit + bonuses counted as pay, once the model has read the deal
    likely_aav: Decimal
    likely_term: int | None
    reported: bool  # the forecast took reported contract talks into account


class Accuracy(BaseModel):
    season_id: int
    built_at: datetime
    in_use: bool  # False: a test was lost, so the site does not show this model's likely contract
    deals: list[PredictedDeal] = []
    ranges: list[RangeTest] = []
    goalies: GoalieDealTest | None = None
    published_since: date | None = None  # the first saved forecast
    published: list[PublishedForecast] = []


class Mover(PlayerSummary):
    """A contract whose value moved because of games played."""

    contract_id: int
    cap_hit: Decimal
    value: Decimal  # now, whole-contract view, a season
    surplus: Decimal
    category: str
    change: Decimal  # dollars a season
    games: int | None = None  # he played in the days counted; None: no boxscores for them
    team_games: int | None = None  # his team's, on the same days
    toi_per_game_sec: float | None = None
    reasons: list[tuple[str, float]] = []  # parts of his game, change in season goals


class Movers(BaseModel):
    season_id: int
    since: datetime | None = None  # the first run compared; None: nothing to compare yet
    until: datetime | None = None
    nights: int = 0  # days of games counted
    left_out: int = 0  # runs in the week not compared: more than the games had changed
    risers: list[Mover] = []
    fallers: list[Mover] = []


class PaidOffPlayer(PlayerSummary):
    """How much of this season's pay a player's own play has been worth so far."""

    contract_id: int
    cap_hit: Decimal
    value: Decimal  # a full season at this season's pace
    earned: Decimal  # the share of `value` for the part of the season played
    paid: bool
    paid_on: date | None = None  # the day of games that did it; None: not known
    # Roughly, for a team that has played an average number of games. None: paid, or not this season.
    games_to_go: int | None = None


class PaidOff(BaseModel):
    season_id: int
    season_progress: Decimal | None = None  # share of the season's games played
    as_of: date | None = None  # the newest day of games counted; None: no runs yet
    tracked_since: date | None = None  # passes before this day have no date
    n_players: int = 0
    n_paid: int = 0
    players: list[PaidOffPlayer] = []


class QuizSeason(BaseModel):
    season_id: int
    games_played: int
    goals: int | None
    assists: int | None
    points: int | None
    toi_per_game_sec: float | None


class QuizDeal(PlayerSummary):
    contract_id: int
    signed: date
    start_season: int
    term: int
    fa_status: str
    signing_team_abbrev: str | None
    salary_cap: Decimal | None  # in the deal's first season
    seasons: list[QuizSeason]  # the last two full ones before he signed, newest first
    cap_hit: Decimal  # the answer
    model_guess: Decimal


class Quiz(BaseModel):
    day: date
    number: int  # 1 on the first day
    first_day: date
    today: date
    deals: list[QuizDeal] = []


# ---------------------------------------------------------------- lineups
class LineupPlayer(PlayerSummary):
    """One place in a lineup. position is his listed one, slot where he plays here."""

    slot: str  # LW, C, RW, LD, RD, G
    sweater_number: int | None
    cap_hit: Decimal | None
    value: Decimal | None  # full-season projection
    value_estimated: bool  # no contract on file, so a rougher estimate (lineups.py)
    category: str | None
    has_page: bool  # False for a player who was never on a roster the site has read
    toi_sec: int | None  # in the game shown, None in the best lineup


class LineupUnit(BaseModel):
    """A forward line or a defence pair, and what it did together this season at 5v5."""

    players: list[LineupPlayer]
    games_together: int | None
    toi_together_sec: Decimal | None
    xgoals_pct: Decimal | None


class LineupGame(BaseModel):
    game_id: int
    game_date: date
    home_team: str
    away_team: str
    home_score: int | None
    away_score: int | None
    last_period_type: str | None


class Lineup(BaseModel):
    forwards: list[LineupUnit]
    defence: list[LineupUnit]
    goalies: list[LineupPlayer]  # starter first
    skater_value: Decimal  # sum over the skaters, the league minimum for those without a value
    unvalued: int  # skaters counted at the minimum: too little play even for an estimate


class LatestLineup(Lineup):
    game: LineupGame
    # shifts: this game's shift chart; earlier_games: estimated from earlier charts;
    # ice_time: no chart at all, ordered by ice time only
    lines_from: str


class TeamLineup(BaseModel):
    team_abbrev: str
    season_id: int
    latest: LatestLineup | None
    best: Lineup | None  # None without model values
    missing: list[LineupPlayer]  # in the best lineup but not dressed in the latest game
    best_gain: Decimal | None  # best skater_value - latest skater_value


# ------------------------------------------------- what teams get for their cap
class CapValuePlayer(BaseModel):
    player_id: int
    first_name: str
    last_name: str
    team_abbrev: str
    position_group: str  # F, D or G
    cap_hit: Decimal
    value: Decimal  # full-season projection
    value_margin: Decimal  # half the 90% range
    entry_level: bool
    on_file: bool  # False: the cap hit is the assumed one of a player without a contract on file
    # no model value: a rough one instead (lineups.py), or the cap hit for goalies and for
    # skaters who have not played enough
    estimated: bool


class CapValue(BaseModel):
    season_id: int
    players: list[CapValuePlayer]
