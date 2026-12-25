"""Next contract for skaters, second version (Ville, 2026-12-25). Pure functions.

The first version (next_contract.py) averaged the ten nearest signed deals for Likely, so it
could never go above them and read every star too low. It also carried the season's value
into the next deal: players of 35 and over were judged on half a season, nobody aged after
36, and defencemen whose defending GAR cannot see were worth the minimum.

Likely: the length first, then the price of a deal of that length.
- Length: ridge regression on production, role, age and experience.
- Price: ridge regression of log(cap hit / cap of the deal's first season) on the same plus
  the length. A one-year deal is far cheaper than a seven-year deal for the same player,
  which is most of what the first version read as noise. The price of the best players has
  climbed since the cap started to jump in 2025; `year` lets it, up to the newest deal.

- The best players' deals follow the fit more closely than the rest, so the step from the log
  fit back to dollars, one factor for everybody, read them 3 to 5% too high. From STAR_PRICE
  up they have their own factor; Likely below it does not move. See _star_smear.
- Performance bonuses count. A one-year deal at 35 or over often pays the minimum plus
  bonuses, and its cap hit leaves them out: read as they stand, those deals said that stars
  of 40 are nearly free. See BONUS_SHARE.

Same team or a new one (Ville, 2026-12-25): the same fit plus one 0/1 for "signed with his
own team", from which a UFA's two prices are moved off Likely. See fit_team. An RFA moves by a
trade or on an offer sheet. About a quarter of RFA deals (60 of 240, December 2026) were signed
with a team that had traded for him since the last season began, for about the same money (4%
more at the same length, standard error 3%), so a trade needs no number of its own. The offer
sheet is priced apart: see OFFER_FACTOR.

Deserved: what his play and his job are worth.
- GAR: his next seasons are forecast directly, one regression per season ahead, on what
  players like him did next (a season not played counts as zero). Shrinking and aging come
  out of the data instead of being added on top.
- Price: least squares of the signed deals on that GAR and on the ice time coaches give him
  at even strength and short-handed. The job is in it because GAR misses most of a
  defenceman's defending. Points are not in it: that is what tells it apart from Likely.
- Star premium (Ville, 2026-12-25): the price above is a straight line, and free agents at
  the very top got more than that. It is a second step on top of the finished price, so
  nobody below STAR_FROM moves. See fit_star.
- Length: the longest whose last year is worth LAST_YEAR_SHARE of the average, within
  next_contract.longest_term.

Judged by walk_forward: every deal is predicted from deals signed in earlier months only.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from statistics import fmean

import numpy as np

from nhl_model.features import AGE_REFERENCE
from nhl_model.next_contract import (
    LAST_YEAR_SHARE,
    MAX_TERM,
    Deserved,
    DeservedYear,
    Offer,
    longest_term,
)
from nhl_model.valuation import MAX_CONTRACT_SHARE

SEASON_GAMES = {20192020: 69, 20202021: 56}  # shortened; 82 otherwise
SEASON_OVER = (4, 5, 6)  # months of signing when the season's totals are known
MIN_GAMES = 40
RECENCY = 0.5  # a season counts this much of the one after it
CAREER_CAP = 600
RIDGE = 3.0
RIDGE_FORECAST = 5.0
OLD_CBA_TERM = 8  # the longest deal among the signed ones
MARKET_START = date(2025, 7, 1)  # the first summer after the cap jump was announced
AHEAD = 5  # seasons forecast from data; after that the yearly loss below
MIN_FORECAST_ROWS = 60
YEARLY_LOSS = ((33, 1.3), (30, 0.8), (0, 0.3))  # GAR a year from this age, past AHEAD
MIN_FIT_DEALS = 150  # fewer: the first version is used
MIN_POSITION_DEALS = 50
MIN_TRAIN = 80  # walk-forward: deals needed before the first prediction
TEST_FROM = 20242025
STAR_PRICE = (0.08, 0.10)  # share of the cap: the stars' own factor starts at, is full from
MIN_STAR_PRICED = 15  # fewer deals above STAR_PRICE: everybody has the same factor
STAR_CUT = 0.85  # of the common factor at the least, so that a better player never costs less
STAR_FROM = 1.5  # standard deviations above both his position and the whole league
STAR_YEARS = 3  # his standing is his forecast over this many seasons
STAR_FADE = (32.0, 34.0)  # full premium up to the first age, none from the second
MIN_STAR_TERM = 3  # shorter deals say little: McDavid's two years were a favour
MIN_STAR_DEALS = 8  # fewer above STAR_FROM: no premium
MIN_TEAM_DEALS = 30  # UFA deals needed on both sides to compare staying with leaving
MAX_TERM_NEW_TEAM = 6  # CBA from 2026-09-16; MAX_TERM is for his own team
# An offer sheet has to be more than his team wants to match. The three since 2019 for players
# above OFFER_FROM paid 0.95 (Aho), 1.6 (Carlsson) and 1.7 (Edvinsson) times Likely at the
# same length: 1.4 on average. The three for smaller players paid 2 to 4 times it, which says
# nothing about a typical one. A judgement on three deals, not a fit.
OFFER_FACTOR = 1.4
OFFER_FROM = 0.04  # share of the cap; below it no estimate
# (age, longest deal). Of the 24 deals since 2005 we know of that were signed at 38 or older,
# one was over two years (Marleau) and one from the age of 40 over one (Whitney). The
# regression alone gave Doughty (38) three or four.
OLD_AGE_TERM = ((39.5, 1), (37.5, 2))

BONUS_FILE = Path(__file__).with_name("performance_bonuses.json")
# How much of the most he can earn in bonuses counts as pay. Most are for games played and
# close to certain, the rest for the team's playoffs. A judgement: Pro Hockey Rumors expected
# Burns to earn 3 M$ of his 4 in 2025-26.
BONUS_SHARE = 0.75


@dataclass(frozen=True)
class Line:
    """One regular season of a skater. Times are season totals in seconds."""

    games: int
    goals: float
    points: float
    toi: float
    ev_toi: float
    pp_toi: float
    sh_toi: float
    gar: float


@dataclass(frozen=True)
class SkaterFacts:
    """What the database holds besides GAR (repository.load_skater_facts)."""

    box: dict[tuple[int, int], Line]  # gar = 0: the run fills it in
    career: dict[int, dict[int, int]]  # player_id -> season_id -> NHL games
    height_cm: dict[int, float]
    centres: set[int]


@dataclass(frozen=True)
class Sheets:
    lines: dict[tuple[int, int], Line]  # (player_id, season_id)
    career: dict[int, dict[int, int]]  # player_id -> season_id -> NHL games
    births: dict[int, date]
    height_cm: dict[int, float]
    centres: set[int]
    defence: set[int]
    season: int  # the season under way
    progress: float = 1.0  # share of it played


@dataclass(frozen=True)
class Profile:
    """A skater as a team saw him on the day of signing."""

    age: float
    defence: float  # 1.0 or 0.0, like the flags below
    centre: float
    height: float
    points: float  # per 82 games, newer seasons count more (also the four below)
    goals: float
    toi: float  # minutes a game
    ev: float
    pp: float
    sh: float
    gar60: float
    available: float  # share of his teams' games played
    career: float  # NHL games before, at most CAREER_CAP


def _before(season: int, k: int) -> int:
    return season - 10001 * k


def _age(born: date, season: int) -> float:
    return (date(season // 10000, *AGE_REFERENCE) - born).days / 365.25


def season_over(signed: date | None) -> bool:
    """Whether the season of the signing had been played. Only season totals are stored, so
    a deal signed in mid-season is read without that season: its totals hold games played
    after the signing."""
    return signed is not None and signed.month in SEASON_OVER


def profile(s: Sheets, player_id: int, season: int, itself: bool = False) -> Profile | None:
    """From the three seasons before `season`, and the season itself if asked."""
    born = s.births.get(player_id)
    if born is None:
        return None
    seen: list[tuple[int, Line]] = []
    for k in range(0 if itself else 1, 4):
        sid = _before(season, k)
        line = s.lines.get((player_id, sid))
        if line and line.games > 0 and line.toi > 0:
            seen.append((sid, line))
    games = sum(x.games for _, x in seen)
    if games < MIN_GAMES:
        return None

    first = season // 10000
    weights = [(RECENCY ** (first - sid // 10000), x) for sid, x in seen]
    g = sum(w * x.games for w, x in weights)
    toi = sum(w * x.toi for w, x in weights)

    def played(sid: int) -> float:
        whole = SEASON_GAMES.get(sid, 82)
        return whole * s.progress if sid == s.season else whole

    return Profile(
        age=_age(born, season),
        defence=float(player_id in s.defence),
        centre=float(player_id in s.centres),
        height=s.height_cm.get(player_id) or 185.0,
        points=82 * sum(w * x.points for w, x in weights) / g,
        goals=82 * sum(w * x.goals for w, x in weights) / g,
        toi=toi / g / 60,
        ev=sum(w * x.ev_toi for w, x in weights) / g / 60,
        pp=sum(w * x.pp_toi for w, x in weights) / g / 60,
        sh=sum(w * x.sh_toi for w, x in weights) / g / 60,
        gar60=sum(w * x.gar for w, x in weights) / toi * 3600,
        available=min(1.0, games / sum(played(sid) for sid, _ in seen)),
        career=min(
            CAREER_CAP, sum(n for sid, n in s.career.get(player_id, {}).items() if sid < season)
        ),
    )


@dataclass(frozen=True)
class Signed:
    """A signed UFA/RFA deal with the profile it was signed on."""

    contract_id: int
    player_id: int
    signed: date
    league: int  # his peers are those seen at the start of this season
    rfa: bool
    term: int
    share: float  # cap hit / cap of the deal's first season
    floor: float  # league minimum as a share of the cap at signing
    cap: float  # of the deal's first season
    profile: Profile
    stayed: bool | None = None  # signed with the team he was on; None: not known
    bonus: float = 0.0  # the most he can earn in performance bonuses, share of the same cap
    dated: bool = True  # False: no signing date on file, `signed` is an assumption

    @property
    def pay(self) -> float:
        """What Likely is fitted to and judged on; Deserved keeps to the cap hit."""
        return self.share + BONUS_SHARE * self.bonus


def load_bonuses(path: Path = BONUS_FILE) -> dict[tuple[int, int], float]:
    """(player_id, first season) -> maximum performance bonuses in dollars."""
    return {
        (b["player_id"], b["start_season"]): float(b["maximum"])
        for b in json.loads(path.read_text(encoding="utf-8"))["bonuses"]
    }


# ---------------------------------------------------------------- regression


@dataclass(frozen=True)
class Ridge:
    mean: np.ndarray
    sd: np.ndarray
    coef: np.ndarray
    const: float

    def __call__(self, x: np.ndarray) -> np.ndarray:
        return (x - self.mean) / self.sd @ self.coef + self.const


def ridge(x: np.ndarray, y: np.ndarray, penalty: float) -> Ridge:
    """Least squares on standardized columns, shrunk; the constant is free."""
    mean, sd = x.mean(axis=0), x.std(axis=0)
    sd[sd == 0] = 1.0
    z = (x - mean) / sd
    coef = np.linalg.solve(z.T @ z + penalty * np.eye(z.shape[1]), z.T @ (y - y.mean()))
    return Ridge(mean, sd, coef, float(y.mean()))


# ---------------------------------------------------------------- likely


def _market_row(p: Profile, rfa: bool) -> list[float]:
    a, pts, t = (p.age - 27) / 4, p.points / 50, (p.toi - 17) / 4
    d, r, h, g = p.defence, float(rfa), (p.height - 185) / 6, p.goals / 20
    old = max(p.age - 31, 0) / 4
    row = [a, pts, t, p.gar60, r, d, old, d * pts, d * t, d * a, pts * pts, t * t, pts * t]
    row += [r * pts, r * d, d * p.gar60, a * pts, old * pts, r * a]
    row += [g, d * g, p.pp, d * p.pp, p.sh, d * p.sh, p.ev, d * p.ev]
    row += [p.available, p.career / 300, h, d * h, p.centre]
    return row


def _length_row(p: Profile, rfa: bool) -> list[float]:
    young, late = min(max(30 - p.age, 0), 8) / 4, min(max(p.age - 31, 0), 4)
    return [*_market_row(p, rfa), young, max(p.age - 34, 0), late]


def _price_row(p: Profile, rfa: bool, term: float, signed: date) -> list[float]:
    u = np.log(min(term, OLD_CBA_TERM)) / np.log(OLD_CBA_TERM)
    level = p.points / 50 + 0.55 * p.defence  # a defenceman's points count for more
    year = min(max((signed - MARKET_START).days / 365.25, -1.0), 1.5)
    return [
        *_market_row(p, rfa),
        u,
        u * rfa,
        u * (level - 0.7),
        year,
        year * max(level - 1, 0),
    ]


@dataclass(frozen=True)
class LikelyFit:
    length: Ridge
    price: Ridge
    smear: float  # mean of exp(residual): the average, not the median, of the log fit
    newest: date  # the market is not projected past the newest deal
    star_smear: float  # the same mean over the deals priced above STAR_PRICE

    def years(self, p: Profile, rfa: bool, max_term: int = OLD_CBA_TERM, shift: float = 0.0) -> int:
        t = float(self.length(np.array([_length_row(p, rfa)]))[0]) + shift
        oldest = next((n for age, n in OLD_AGE_TERM if p.age >= age), max_term)
        return min(max(round(t), 1), max_term, oldest)

    def share(self, p: Profile, rfa: bool, term: int, floor: float, on: date) -> float:
        row = _price_row(p, rfa, term, min(on, self.newest))
        got = float(np.exp(self.price(np.array([row]))[0]) * self.smear)
        start, full = STAR_PRICE
        star = min(max((got - start) / (full - start), 0.0), 1.0)
        got *= 1 + star * (self.star_smear / self.smear - 1)
        return min(max(got, floor), MAX_CONTRACT_SHARE)


def _star_smear(fitted: np.ndarray, actual: np.ndarray, smear: float) -> float:
    """Mean of actual / fitted over the deals the fit prices as stars'. Picked by the fitted
    price, not the actual one: the latter would pick those who got more than expected.
    Never above `smear`: this only takes back what the common factor adds too much."""
    top = fitted * smear >= STAR_PRICE[1]
    if top.sum() < MIN_STAR_PRICED:
        return smear
    return min(max(float((actual[top] / fitted[top]).mean()), STAR_CUT * smear), smear)


def fit_likely(deals: list[Signed]) -> LikelyFit:
    lx = np.array([_length_row(d.profile, d.rfa) for d in deals])
    px = np.array([_price_row(d.profile, d.rfa, d.term, d.signed) for d in deals])
    y = np.log([d.pay for d in deals])
    length = ridge(lx, np.array([min(d.term, OLD_CBA_TERM) for d in deals], float), RIDGE)
    price = ridge(px, y, RIDGE)
    fitted = np.exp(price(px))
    smear = float((np.exp(y) / fitted).mean())
    return LikelyFit(
        length=length,
        price=price,
        smear=smear,
        newest=max(d.signed for d in deals),
        star_smear=_star_smear(fitted, np.exp(y), smear),
    )


@dataclass(frozen=True)
class TeamFit:
    """UFA deals signed with the player's own team against those signed with a new one."""

    price: float  # log of the price of staying / leaving, same player and length
    years: float  # how much longer the deal of one who stays is
    stay_share: float  # of UFA deals; Likely is the average over both kinds
    n: int

    def move(self, stays: bool) -> tuple[float, float]:
        """(factor on Likely's price at the same length, shift in years)."""
        off = (1.0 if stays else 0.0) - self.stay_share
        return float(np.exp(self.price * off)), self.years * off


def fit_team(deals: list[Signed]) -> TeamFit | None:
    """Likely's own regressions with one more column. RFA deals are kept for the other
    columns, but all of them are with the own team, so they say nothing about this one."""
    known = [d for d in deals if d.rfa or d.stayed is not None]
    ufa = [d for d in known if not d.rfa]
    stay = sum(bool(d.stayed) for d in ufa)
    if min(stay, len(ufa) - stay) < MIN_TEAM_DEALS:
        return None
    share = stay / len(ufa)
    side = [share if d.rfa else float(bool(d.stayed)) for d in known]
    lx = [[*_length_row(d.profile, d.rfa), o] for d, o in zip(known, side, strict=True)]
    px = [
        [*_price_row(d.profile, d.rfa, d.term, d.signed), o]
        for d, o in zip(known, side, strict=True)
    ]
    years = np.array([min(d.term, OLD_CBA_TERM) for d in known], float)
    length = ridge(np.array(lx), years, RIDGE)
    price = ridge(np.array(px), np.log([d.pay for d in known]), RIDGE)
    return TeamFit(
        price=float(price.coef[-1] / price.sd[-1]),
        years=float(length.coef[-1] / length.sd[-1]),
        stay_share=share,
        n=len(ufa),
    )


def by_team(
    fit: LikelyFit,
    team: TeamFit | None,
    p: Profile,
    rfa: bool,
    floor: float,
    on: date,
    years: int | None = None,
) -> tuple[Offer | None, Offer | None]:
    """(with his own team, with a new team), as shares of the cap; None: no estimate.
    years: his length if it is known."""
    if rfa:
        t = min(years, MAX_TERM) if years else fit.years(p, rfa, MAX_TERM)
        stay = Offer(fit.share(p, rfa, t, floor, on), t)
        if stay.aav < OFFER_FROM:
            return stay, None
        t = min(t, MAX_TERM_NEW_TEAM)
        got = fit.share(p, rfa, t, floor, on) * OFFER_FACTOR
        return stay, Offer(min(got, MAX_CONTRACT_SHARE), t)
    if team is None:
        return None, None

    def offer(stays: bool, longest: int) -> Offer:
        factor, shift = team.move(stays)
        t = min(years, longest) if years else fit.years(p, rfa, longest, shift)
        return Offer(
            min(max(fit.share(p, rfa, t, floor, on) * factor, floor), MAX_CONTRACT_SHARE), t
        )

    return offer(True, MAX_TERM), offer(False, MAX_TERM_NEW_TEAM)


@dataclass(frozen=True)
class PredictedDeal:
    """One deal of the walk-forward test. Prices are shares of deal.cap, like deal.pay."""

    deal: Signed
    predicted: float
    predicted_term: int
    known_term: float  # the price given the length he really signed for
    first: float  # the first version's


@dataclass(frozen=True)
class WalkForward:
    """Every deal since TEST_FROM predicted from deals signed in earlier months. Dollars."""

    n: int
    mae: float
    mae_known_term: float  # the price given the length he really signed for
    mae_first: float  # the first version, on the same deals and the same history
    bias: float  # predicted less actual
    mae_term: float
    low: float  # half of the deals ended up between low and high times the prediction
    high: float
    deals: tuple[PredictedDeal, ...] = ()

    @property
    def passed(self) -> bool:
        return self.n > 0 and self.mae < self.mae_first


def walk_forward(deals: list[Signed], first_version) -> WalkForward | None:
    """first_version(deal, earlier deals) -> cap share, or None."""
    start = date(TEST_FROM // 10000, 7, 1)
    months = sorted({(d.signed.year, d.signed.month) for d in deals if d.signed >= start})
    rows: list[PredictedDeal] = []
    for y, m in months:
        now = date(y, m, 1)
        past = [d for d in deals if d.signed < now]
        if len(past) < MIN_TRAIN:
            continue
        fit = fit_likely(past)
        for d in deals:
            if (d.signed.year, d.signed.month) != (y, m):
                continue
            old = first_version(d, past)
            if old is None:
                continue
            t = fit.years(d.profile, d.rfa)
            got = fit.share(d.profile, d.rfa, t, d.floor, now)
            known = fit.share(d.profile, d.rfa, d.term, d.floor, now)
            rows.append(PredictedDeal(d, got, t, known, old))
    if not rows:
        return None
    low, high = np.quantile([r.deal.pay / r.predicted for r in rows], [0.25, 0.75])
    return WalkForward(
        n=len(rows),
        mae=fmean(abs(r.predicted - r.deal.pay) * r.deal.cap for r in rows),
        mae_known_term=fmean(abs(r.known_term - r.deal.pay) * r.deal.cap for r in rows),
        mae_first=fmean(abs(r.first - r.deal.pay) * r.deal.cap for r in rows),
        bias=fmean((r.predicted - r.deal.pay) * r.deal.cap for r in rows),
        mae_term=fmean(abs(r.predicted_term - r.deal.term) for r in rows),
        low=float(low),
        high=float(high),
        deals=tuple(rows),
    )


# ---------------------------------------------------------------- deserved


def _forecast_row(p: Profile) -> list[float]:
    g, young = p.gar60 * p.toi / 60 * 82, max(25 - p.age, 0)
    old = max(p.age - 30, 0)
    return [g, p.points, p.pp, p.ev, p.available, p.age, old, young, young * g]


Forecast = dict[float, list[Ridge]]  # defence flag -> one fit per season ahead


def fit_forecast(s: Sheets, before: int) -> Forecast:
    """On every skater who played in a season of the data; outcomes before `before`."""
    first = min(sid for _, sid in s.lines) // 10000 + 2
    rows: dict[float, list[tuple[list[float], int, int]]] = {0.0: [], 1.0: []}
    for pid, sid in s.lines:
        if sid >= before or sid // 10000 < first:
            continue
        p = profile(s, pid, sid)
        if p is not None:
            rows[p.defence].append((_forecast_row(p), pid, sid))
    out: Forecast = {}
    for pos, rs in rows.items():
        fits = []
        for h in range(AHEAD):
            got = [(x, pid, sid + 10001 * h) for x, pid, sid in rs if sid + 10001 * h < before]
            if len(got) < MIN_FORECAST_ROWS:
                break
            y = []
            for _, pid, sid in got:
                line = s.lines.get((pid, sid))
                y.append(line.gar * 82 / SEASON_GAMES.get(sid, 82) if line else 0.0)
            fits.append(ridge(np.array([x for x, _, _ in got]), np.array(y), RIDGE_FORECAST))
        out[pos] = fits
    return out


def forecast(f: Forecast, p: Profile, years: int) -> list[float]:
    """GAR in each of the next `years` seasons, the first one being the profile's season."""
    fits = f[p.defence]
    x = np.array([_forecast_row(p)])
    out = [float(fit(x)[0]) for fit in fits[:years]]
    while len(out) < years:
        age = p.age + len(out)
        out.append(out[-1] - next(loss for a, loss in YEARLY_LOSS if age >= a))
    return out


def _job(p: Profile) -> list[float]:
    """Minutes a coach trusts him with, above what a fringe player of the position gets."""
    return [max(p.ev - (14 if p.defence else 10), 0.0), p.sh]


@dataclass(frozen=True)
class Worth:
    """Share of the cap above the minimum: UFA price, so no RFA discount (Q3)."""

    per_goal: float
    per_ev: float
    per_sh: float
    rfa: float

    def share(self, gar: float, p: Profile, floor: float) -> float:
        ev, sh = _job(p)
        got = floor + self.per_goal * gar + self.per_ev * ev + self.per_sh * sh
        return min(max(got, floor), MAX_CONTRACT_SHARE)


def fit_worth(deals: Iterable[Signed], f: Forecast) -> Worth | None:
    """One position's signed deals; None if there are too few to price."""
    x, y = [], []
    for d in deals:
        gar = fmean(forecast(f, d.profile, min(d.term, OLD_CBA_TERM)))
        x.append([gar, *_job(d.profile), float(d.rfa)])
        y.append(d.share - d.floor)
    if len(x) < MIN_POSITION_DEALS:
        return None
    b = np.linalg.lstsq(np.array(x), np.array(y), rcond=None)[0]
    return Worth(*(float(v) for v in b))


@dataclass(frozen=True)
class League:
    """Every skater of a season: his position and his forecast over STAR_YEARS."""

    profiles: list[Profile]
    gar: list[float]


def league(s: Sheets, f: Forecast, season: int) -> League:
    """Those who played in the season before `season`, as seen at its start."""
    last = _before(season, 1)
    got = [profile(s, pid, season) for pid, sid in s.lines if sid == last]
    ps = [p for p in got if p is not None and f[p.defence]]
    return League(ps, [fmean(forecast(f, p, STAR_YEARS)) for p in ps])


def standing(p: Profile, gar: float, lg: League, worth: dict[float, Worth]) -> float:
    """How far above the others he is, in standard deviations: the smaller of his GAR
    against his position and his price against every skater."""

    def above(x: float, others: list[float]) -> float:
        sd = float(np.std(others))
        return (x - fmean(others)) / sd if sd > 0 else 0.0

    same = [g for q, g in zip(lg.profiles, lg.gar, strict=True) if q.defence == p.defence]
    prices = [
        worth[q.defence].share(g, q, 0.0)
        for q, g in zip(lg.profiles, lg.gar, strict=True)
        if q.defence in worth
    ]
    if len(same) < 2 or p.defence not in worth:
        return 0.0
    return min(above(gar, same), above(worth[p.defence].share(gar, p, 0.0), prices))


@dataclass(frozen=True)
class Star:
    """Share of the cap added per standard deviation above STAR_FROM."""

    per_sd: float
    top: float  # the best standing among the deals it is fitted on; no premium beyond it
    n: int

    def share(self, z: float, age: float) -> float:
        full, none = STAR_FADE
        fade = min(max((none - age) / (none - full), 0.0), 1.0)
        return self.per_sd * max(min(z, self.top) - STAR_FROM, 0.0) * fade


def fit_star(
    deals: Iterable[Signed], f: Forecast, worth: dict[float, Worth], leagues: dict[int, League]
) -> Star | None:
    """What free agents in their prime got above the straight-line price, by standing.
    leagues: by Signed.league. RFA deals are left out: the team's rights hold
    their price down."""
    x, y = [], []
    for d in deals:
        p = d.profile
        if d.rfa or d.term < MIN_STAR_TERM or p.age > STAR_FADE[0] or p.defence not in worth:
            continue
        z = standing(p, fmean(forecast(f, p, STAR_YEARS)), leagues[d.league], worth)
        if z > STAR_FROM:
            gar = fmean(forecast(f, p, min(d.term, OLD_CBA_TERM)))
            x.append(z)
            y.append(d.share - worth[p.defence].share(gar, p, d.floor))
    if len(x) < MIN_STAR_DEALS:
        return None
    over = np.array(x) - STAR_FROM
    return Star(max(float(over @ np.array(y) / (over @ over)), 0.0), max(x), len(x))


def deserved(
    p: Profile,
    f: Forecast,
    worth: Worth,
    path: list[tuple[int, float, float]],
    star: float = 0.0,
) -> Deserved:
    """path: (season, cap, minimum) for the seasons of the new deal. star: his premium as a
    share of the cap (Star.share)."""
    gar = forecast(f, p, len(path))
    plain = [worth.share(g, p, low / cap) for g, (_, cap, low) in zip(gar, path, strict=True)]
    # A share of the first season's cap, as it was fitted: it does not grow with the cap.
    first_cap = path[0][1]
    shares = [
        min(v + star * first_cap / cap, MAX_CONTRACT_SHARE)
        for v, (_, cap, _) in zip(plain, path, strict=True)
    ]
    years = [
        DeservedYear(sid, cap, g, v * cap)
        for (sid, cap, _), g, v in zip(path, gar, shares, strict=True)
    ]
    ceiling = MAX_CONTRACT_SHARE * first_cap
    aav = {n: min(fmean(y.value for y in years[:n]), ceiling) for n in range(1, len(path) + 1)}
    longest = longest_term(shares[0], path[0][2] / path[0][1], p.age, len(path))
    best = max(
        n for n in range(1, longest + 1) if shares[n - 1] >= LAST_YEAR_SHARE * fmean(shares[:n])
    )
    without = min(
        fmean(v * cap for v, (_, cap, _) in zip(plain[:best], path, strict=False)), ceiling
    )
    return Deserved(years, aav, best, star=aav[best] - without if star > 0 else 0.0)
