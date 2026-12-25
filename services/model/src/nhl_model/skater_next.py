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

Deserved: what his play and his job are worth.
- GAR: his next seasons are forecast directly, one regression per season ahead, on what
  players like him did next (a season not played counts as zero). Shrinking and aging come
  out of the data instead of being added on top.
- Price: least squares of the signed deals on that GAR and on the ice time coaches give him
  at even strength and short-handed. The job is in it because GAR misses most of a
  defenceman's defending. Points are not in it: that is what tells it apart from Likely.
- Length: the longest whose last year is worth LAST_YEAR_SHARE of the average, within
  next_contract.longest_term.

Judged by walk_forward: every deal is predicted from deals signed in earlier months only.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from statistics import fmean

import numpy as np

from nhl_model.next_contract import (
    LAST_YEAR_SHARE,
    Deserved,
    DeservedYear,
    longest_term,
)
from nhl_model.valuation import MAX_CONTRACT_SHARE

SEASON_GAMES = {20192020: 69, 20202021: 56}  # shortened; 82 otherwise
# Share of the season played by the end of the month before a signing.
SHARE_BY_MONTH = {11: 0.15, 12: 0.3, 1: 0.45, 2: 0.62, 3: 0.8, 4: 1.0, 5: 1.0, 6: 1.0}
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
    return (date(season // 10000, 10, 1) - born).days / 365.25


def season_share(signed: date | None) -> float:
    """How much of the season of the signing had been played."""
    return SHARE_BY_MONTH.get(signed.month, 0.0) if signed else 0.0


def profile(s: Sheets, player_id: int, season: int, share: float = 0.0) -> Profile | None:
    """From the three seasons before `season`, and `share` of the season itself."""
    born = s.births.get(player_id)
    if born is None:
        return None
    seen: list[tuple[int, float, Line]] = []  # season, share known, line
    if share > 0:
        known = min(1.0, share / s.progress) if season == s.season else share
        if line := s.lines.get((player_id, season)):
            seen.append((season, known, line))
    for k in (1, 2, 3):
        if line := s.lines.get((player_id, _before(season, k))):
            seen.append((_before(season, k), 1.0, line))
    seen = [x for x in seen if x[2].games > 0 and x[2].toi > 0]
    games = sum(w * x.games for _, w, x in seen)
    if games < MIN_GAMES:
        return None

    first = season // 10000
    weights = [(w * RECENCY ** (first - sid // 10000), x) for sid, w, x in seen]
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
        available=min(1.0, games / sum(w * played(sid) for sid, w, _ in seen)),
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
    rfa: bool
    term: int
    share: float  # cap hit / cap of the deal's first season
    floor: float  # league minimum as a share of the cap at signing
    cap: float  # of the deal's first season
    profile: Profile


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

    def years(self, p: Profile, rfa: bool, max_term: int = OLD_CBA_TERM) -> int:
        t = float(self.length(np.array([_length_row(p, rfa)]))[0])
        return min(max(round(t), 1), max_term)

    def share(self, p: Profile, rfa: bool, term: int, floor: float, on: date) -> float:
        row = _price_row(p, rfa, term, min(on, self.newest))
        got = float(np.exp(self.price(np.array([row]))[0]) * self.smear)
        return min(max(got, floor), MAX_CONTRACT_SHARE)


def fit_likely(deals: list[Signed]) -> LikelyFit:
    lx = np.array([_length_row(d.profile, d.rfa) for d in deals])
    px = np.array([_price_row(d.profile, d.rfa, d.term, d.signed) for d in deals])
    y = np.log([d.share for d in deals])
    length = ridge(lx, np.array([min(d.term, OLD_CBA_TERM) for d in deals], float), RIDGE)
    price = ridge(px, y, RIDGE)
    return LikelyFit(
        length, price, float(np.exp(y - price(px)).mean()), max(d.signed for d in deals)
    )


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

    @property
    def passed(self) -> bool:
        return self.n > 0 and self.mae < self.mae_first


def walk_forward(deals: list[Signed], first_version) -> WalkForward | None:
    """first_version(deal, earlier deals) -> cap share, or None."""
    start = date(TEST_FROM // 10000, 7, 1)
    months = sorted({(d.signed.year, d.signed.month) for d in deals if d.signed >= start})
    rows = []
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
            rows.append((d, got, known, old, abs(t - d.term)))
    if not rows:
        return None
    low, high = np.quantile([d.share / got for d, got, *_ in rows], [0.25, 0.75])
    return WalkForward(
        n=len(rows),
        mae=fmean(abs(got - d.share) * d.cap for d, got, *_ in rows),
        mae_known_term=fmean(abs(k - d.share) * d.cap for d, _, k, *_ in rows),
        mae_first=fmean(abs(o - d.share) * d.cap for d, _, _, o, _ in rows),
        bias=fmean((got - d.share) * d.cap for d, got, *_ in rows),
        mae_term=fmean(t for *_, t in rows),
        low=float(low),
        high=float(high),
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


def deserved(
    p: Profile, f: Forecast, worth: Worth, path: list[tuple[int, float, float]]
) -> Deserved:
    """path: (season, cap, minimum) for the seasons of the new deal."""
    gar = forecast(f, p, len(path))
    shares = [worth.share(g, p, low / cap) for g, (_, cap, low) in zip(gar, path, strict=True)]
    years = [
        DeservedYear(sid, cap, g, v * cap)
        for (sid, cap, _), g, v in zip(path, gar, shares, strict=True)
    ]
    ceiling = MAX_CONTRACT_SHARE * path[0][1]
    aav = {n: min(fmean(y.value for y in years[:n]), ceiling) for n in range(1, len(path) + 1)}
    longest = longest_term(shares[0], path[0][2] / path[0][1], p.age, len(path))
    best = 1
    while best < longest and shares[best] >= LAST_YEAR_SHARE * fmean(shares[: best + 1]):
        best += 1
    return Deserved(years, aav, best)
