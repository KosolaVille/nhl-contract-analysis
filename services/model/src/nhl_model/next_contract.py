"""Next contract for upcoming RFAs and UFAs (Ville, Q1-Q8, 2026-12-11). Pure functions.

Two answers for every skater whose contract ends after the season being valued:

Deserved: what his play is worth. The full-season projection is moved along the aging
curve for every season of a new deal and priced like any value (the per-position price
per goal, no RFA discount; Q3). For each term of 1..MAX_TERM years the AAV is the average
yearly value, at most 20 % of the first season's cap (the CBA maximum). The best term is the
longest one whose last year is still worth at least LAST_YEAR_SHARE of the average, in share
of each season's cap (cap growth alone keeps nobody worth it), and that ends by the season
he plays at MAX_END_AGE.

Likely: what the market will probably pay him. The K signed UFA/RFA deals nearest to him
(same position group, same status) on age at signing and the platform before it (points
per 82, ice time per game, offensive and defensive GAR per 60), each weighted by
1 / (distance + DIST_EPS). AAV = the weighted cap share scaled to the next season's cap;
term = the weighted median term. Points are in because the market pays for points more
than for GAR. The term is held to MAX_TERM.

Q7: a leave-one-out test predicts every signed deal from the others (no deal of the same
player) and compares the error with the market fit (the per-position price per goal with
the RFA term), also refitted without the deal. Likely goes public only if it is better.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from math import sqrt
from statistics import fmean, pstdev

from nhl_model.aging import Curve, age_change
from nhl_model.talks import Talks
from nhl_model.valuation import MAX_CONTRACT_SHARE, Market, dollars

# CBA from 2026-09-16: 7 years with the player's own team, 6 with a new one (was 8 and 7).
MAX_TERM = 7
LAST_YEAR_SHARE = 0.75
# Share of the cap -> years: about four in five signed deals of that size are no longer
# (2024-26 signings). Minimum-salary players read "1.0 M$ x 7" without it (2026-12-25).
LENGTH_BY_SIZE = ((0.02, 2), (0.03, 3), (0.045, 4), (0.07, 6))
MAX_END_AGE = 37  # the suggested term ends by the season he plays at this age (2026-12-11)
K = 10
SHOWN = 5  # comparables shown on the player page (Q5)
DIST_EPS = 0.25
MIN_PLATFORM_GP = 40  # games in the platform seasons for a deal to be a comparable
UFA_AGE = 27  # with no expiry status stored: 27 or older on 1 July -> UFA (CBA, simplified)
FEATURES = ("age", "points_per82", "toi_per_game", "off_per60", "def_per60")
OFFENCE = ("ev_offense", "finishing", "powerplay", "shooting", "playmaking")
DEFENCE = ("ev_defense", "penalty_kill", "hd_defense", "blocks", "usage")


@dataclass(frozen=True)
class Platform:
    """A player's play in the seasons before a signing (or before free agency)."""

    games: int
    points_per82: float
    toi_per_game: float  # minutes
    off_per60: float  # GAR per 60 from offensive components
    def_per60: float  # GAR per 60 from defensive components


@dataclass(frozen=True)
class SeasonLine:
    """Box score and GAR split for one player-season."""

    games: int
    points: float
    toi_sec: float
    offence: float  # GAR from OFFENCE components
    defence: float  # GAR from DEFENCE components


def longest_term(first_share: float, floor: float, age: float | None, years: int) -> int:
    """The longest deal to offer: by size, by age, and one year at replacement level.
    first_share, floor: his first season's worth and the minimum, as shares of the cap."""
    if first_share <= floor:
        return 1
    size = next((n for top, n in LENGTH_BY_SIZE if first_share < top), MAX_TERM)
    by_age = years if age is None else int(MAX_END_AGE - age) + 1
    return max(1, min(years, size, by_age))


def split(components: dict[str, float]) -> tuple[float, float]:
    return (
        sum(components.get(k, 0.0) for k in OFFENCE),
        sum(components.get(k, 0.0) for k in DEFENCE),
    )


def platform(lines: list[SeasonLine]) -> Platform | None:
    games = sum(x.games for x in lines)
    toi = sum(x.toi_sec for x in lines)
    if games <= 0 or toi <= 0:
        return None
    return Platform(
        games=games,
        points_per82=82 * sum(x.points for x in lines) / games,
        toi_per_game=toi / games / 60,
        off_per60=sum(x.offence for x in lines) / toi * 3600,
        def_per60=sum(x.defence for x in lines) / toi * 3600,
    )


@dataclass(frozen=True)
class Deal:
    """A signed UFA/RFA deal, as a comparable."""

    contract_id: int
    player_id: int
    position_group: str
    status: str  # RFA | UFA (signing status)
    signing_season: int
    age: float
    cap_pct: float  # cap hit / cap of the signing season
    term: int
    cap_hit: float
    platform: Platform

    def features(self) -> dict[str, float]:
        return _features(self.age, self.platform)


def _features(age: float, p: Platform) -> dict[str, float]:
    return {
        "age": age,
        "points_per82": p.points_per82,
        "toi_per_game": p.toi_per_game,
        "off_per60": p.off_per60,
        "def_per60": p.def_per60,
    }


Scales = dict[str, float]


def scales(deals: list[Deal]) -> Scales:
    """Standard deviation of each feature over the deals (1.0 where it is zero)."""
    out = {}
    for f in FEATURES:
        xs = [d.features()[f] for d in deals]
        sd = pstdev(xs) if len(xs) > 1 else 0.0
        out[f] = sd if sd > 0 else 1.0
    return out


# Term candidate (machine run 2026-12-11: Kucherov, 33, read a likely 8 years): age counts
# this many times in the match for the term only. Used if it lowers the term error (LOO).
TERM_AGE_WEIGHT = 3.0


def distance(
    a: dict[str, float], b: dict[str, float], sc: Scales, age_weight: float = 1.0
) -> float:
    return sqrt(
        sum(((a[f] - b[f]) / sc[f]) ** 2 * (age_weight**2 if f == "age" else 1.0) for f in FEATURES)
    )


@dataclass(frozen=True)
class Neighbour:
    deal: Deal
    distance: float
    weight: float


def nearest(
    deals: list[Deal],
    position_group: str,
    status: str,
    age: float,
    p: Platform,
    sc: Scales,
    k: int = K,
    exclude_player: int | None = None,
    age_weight: float = 1.0,
) -> list[Neighbour]:
    me = _features(age, p)
    pool = [
        d
        for d in deals
        if d.position_group == position_group
        and d.status == status
        and d.player_id != exclude_player
    ]
    ranked = sorted(
        ((d, distance(me, d.features(), sc, age_weight)) for d in pool),
        key=lambda x: (x[1], x[0].contract_id),
    )[:k]
    return [Neighbour(d, dist, 1 / (dist + DIST_EPS)) for d, dist in ranked]


def weighted_median(values: list[float], weights: list[float]) -> float:
    pairs = sorted(zip(values, weights, strict=True))
    half = sum(weights) / 2
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= half:
            return v
    return pairs[-1][0]


@dataclass(frozen=True)
class Offer:
    aav: float  # skater_next.by_team gives a share of the cap, Likely holds dollars
    term: int


@dataclass(frozen=True)
class Likely:
    cap_pct: float
    aav: float
    term: int
    neighbours: list[Neighbour]
    # Second version only (skater_next.py): the price at each length, and the range half of
    # such deals end up in.
    aav_by_term: dict[int, float] | None = None
    low: float | None = None
    high: float | None = None
    stay: Offer | None = None  # with the team he is on
    new: Offer | None = None  # with another team; an offer sheet for an RFA
    # What the press has reported of his talks, and what the model alone said (talks.py).
    talks: Talks | None = None
    model: Offer | None = None


def likely_term(neighbours: list[Neighbour]) -> int:
    ws = [n.weight for n in neighbours]
    return round(weighted_median([float(n.deal.term) for n in neighbours], ws))


def likely(
    neighbours: list[Neighbour],
    cap: float,
    term_neighbours: list[Neighbour] | None = None,
    max_term: int | None = None,
) -> Likely | None:
    """term_neighbours: a separate match for the term (age-weighted), if in use.
    max_term: the longest deal allowed now; many comparables were signed under older rules.
    None (the leave-one-out test) leaves the term as the comparables give it."""
    if not neighbours:
        return None
    ws = [n.weight for n in neighbours]
    pct = sum(n.deal.cap_pct * n.weight for n in neighbours) / sum(ws)
    term = likely_term(term_neighbours or neighbours)
    if max_term is not None:
        term = min(term, max_term)
    return Likely(pct, pct * cap, term, neighbours)


@dataclass(frozen=True)
class DeservedYear:
    season_id: int
    cap: float
    gar: float
    value: float


@dataclass(frozen=True)
class Deserved:
    years: list[DeservedYear]  # MAX_TERM seasons from the first of the new deal
    aav_by_term: dict[int, float]  # term -> AAV
    best_term: int
    star: float = 0.0  # the superstar premium in the AAV at best_term (skater_next.Star)

    @property
    def aav(self) -> float:
        return self.aav_by_term[self.best_term]


def deserved(
    *,
    gar: float,
    toi_sec: float,
    position_group: str,
    age_now: float | None,
    path: list[tuple[int, float, float]],
    market: Market,
    curve: Curve,
    age_at: Callable[[int], float | None],
) -> Deserved:
    """gar: the full-season projection for the season now (age_now); path: (season, cap,
    minimum) for the seasons of the new deal; age_at: the player's age in a season."""
    hours = toi_sec / 3600
    years = []
    for season, cap, minimum in path:
        shift = 0.0
        later = age_at(season)
        if age_now is not None and later is not None:
            shift = age_change(curve, position_group, age_now, later) * hours
        g = gar + shift
        years.append(DeservedYear(season, cap, g, dollars(g, cap, minimum, market)))
    # The CBA caps the AAV at 20 % of the cap of the deal's first season, whatever the cap
    # does later (machine run 2026-12-11: Makar read 25 M$ with later caps +5 %/yr).
    ceiling = MAX_CONTRACT_SHARE * path[0][1]
    by_term = {n: min(fmean(y.value for y in years[:n]), ceiling) for n in range(1, len(years) + 1)}
    # Judged in share of the cap, so cap growth alone cannot keep a declining player's
    # last year "worth it"; and no deal runs past MAX_END_AGE (32-39-year-olds read 8 years).
    shares = [y.value / y.cap for y in years]
    floor = path[0][2] / path[0][1]
    longest = longest_term(shares[0], floor, age_at(path[0][0]), len(years))
    best = max(
        n for n in range(1, longest + 1) if shares[n - 1] >= LAST_YEAR_SHARE * fmean(shares[:n])
    )
    return Deserved(years, by_term, best)


@dataclass(frozen=True)
class Extension:
    """A deal already signed for the next season (Q8): shown next to the prediction."""

    contract_id: int
    cap_hit: float
    term: int
    cap_pct: float


@dataclass(frozen=True)
class NextContract:
    player_id: int
    contract_id: int  # the expiring contract
    position_group: str
    status: str  # RFA | UFA at free agency
    age: float | None  # in the first season of the new deal
    deserved: Deserved
    likely: Likely | None
    extension: Extension | None = None

    @property
    def gap(self) -> float | None:
        """Deserved - Likely AAV: > 0, the market likely pays him less than he is worth."""
        return None if self.likely is None else self.deserved.aav - self.likely.aav


def fa_status(expiry_status: str | None, age_on_july_1: float | None) -> str:
    if expiry_status in ("RFA", "UFA"):
        return expiry_status
    if age_on_july_1 is not None and age_on_july_1 >= UFA_AGE:
        return "UFA"
    return "RFA"


@dataclass(frozen=True)
class LooTest:
    """Q7: leave-one-out error of the comparables vs the market fit, in cap share."""

    n: int
    mae_comparables: float
    mae_market: float
    by_group: dict[str, tuple[int, float, float]] = field(default_factory=dict)
    # Term error in years: the plain match vs the age-weighted one (TERM_AGE_WEIGHT).
    mae_term: float = 0.0
    mae_term_age: float = 0.0

    @property
    def term_by_age(self) -> bool:
        return self.n > 0 and self.mae_term_age < self.mae_term

    @property
    def passed(self) -> bool:
        return self.n > 0 and self.mae_comparables < self.mae_market


def loo_test(
    deals: list[Deal],
    market_pred: dict[int, float],
) -> LooTest:
    """market_pred: contract_id -> the market fit's cap share for the deal, fitted without
    it. Deals without one are left out of both errors."""
    sc = scales(deals)
    errs: dict[str, list[tuple[float, float]]] = {}
    term_errs: list[tuple[float, float]] = []
    for d in deals:
        if d.contract_id not in market_pred:
            continue
        nb = nearest(deals, d.position_group, d.status, d.age, d.platform, sc, K, d.player_id)
        guess = likely(nb, 1.0)
        if guess is None:
            continue
        e = (abs(guess.cap_pct - d.cap_pct), abs(market_pred[d.contract_id] - d.cap_pct))
        by_age = nearest(
            deals,
            d.position_group,
            d.status,
            d.age,
            d.platform,
            sc,
            K,
            d.player_id,
            TERM_AGE_WEIGHT,
        )
        term_errs.append((abs(guess.term - d.term), abs(likely_term(by_age) - d.term)))
        errs.setdefault(f"{d.position_group} {d.status}", []).append(e)
    flat = [e for es in errs.values() for e in es]
    if not flat:
        return LooTest(0, 0.0, 0.0)
    return LooTest(
        len(flat),
        fmean(a for a, _ in flat),
        fmean(b for _, b in flat),
        {g: (len(es), fmean(a for a, _ in es), fmean(b for _, b in es)) for g, es in errs.items()},
        fmean(a for a, _ in term_errs),
        fmean(b for _, b in term_errs),
    )
