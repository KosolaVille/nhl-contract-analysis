"""Contract valuation, step 3: what a skater's projected GAR is worth in dollars. Pure functions.

Decisions (Ville, 2026-12-09):
- Value = on-ice impact (projected GAR) priced at what the league pays per goal.
- The price per goal is fitted on UFA and RFA contracts (no entry-level deals), with a
  separate RFA term so cheaper RFA deals do not drag the price down. The RFA term is also
  shown as what RFA status saved the team.
- Value is measured above replacement: a 0-GAR player is worth the league minimum.
- The interval comes from the projection error measured in the backtest.
- Categories (Ville, 2026-12-09, replaces Q21): position-relative, see relative_categories.
  The old rule, still available with --interval-category, used the 50 % interval:
  Bargain if all of it is above the cap hit, Overpay if all of it is below, Dead money if the projection is at least 60 % likely at or below replacement while the
  cap hit is over twice the minimum, otherwise Fair.

The market fit, per contract signed at season s:
    cap_pct - min_pct(s) = price * projected_gar + rfa_discount * is_rfa
For defencemen the job is priced beside GAR (role.py): + ev x hours + sh x hours.
Here cap_pct is the cap hit as a share of the cap in s, and projected_gar is what the
player projected to at signing (seasons before s only). Least squares, no intercept:
replacement level sits at the minimum by definition.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from math import hypot
from statistics import NormalDist

from nhl_model.backtest import Reliability, per60
from nhl_model.features import SEASON_WEIGHTS, previous_seasons
from nhl_model.gar import COMPONENTS, GarRow
from nhl_model.role import Role

Z90 = 1.645  # two-sided 90 % interval (shown)
Z50 = 0.674  # two-sided 50 % interval (decides the category)
FULL_SEASON_TOI_SEC = 72_000  # 20 min x 60 games; ice time weights cap at this


def signing_season(signed: date | None, start_season: int) -> int:
    """Season in force on the signing date (seasons turn over on 1 July)."""
    if signed is None:
        return start_season
    y = signed.year if signed.month >= 7 else signed.year - 1
    return y * 10000 + y + 1


@dataclass(frozen=True)
class Projection:
    player_id: int
    target: int
    position_group: str
    toi_sec: float  # expected ice time
    components: dict[str, float]  # projected goals per component
    replacement: float
    gar: float
    gar_low: float
    gar_high: float
    gar_low50: float = 0.0
    gar_high50: float = 0.0
    # In-season valuation (Q1, 2026-12-10): GAR already earned this season, and the
    # full-season projection used for later contract years.
    realized_gar: float | None = None
    realized_toi_sec: float | None = None
    gar_full: float | None = None
    # This season's own components so far (finishing and penalties shrunk), for the
    # "This season" view.
    realized_components: dict[str, float] | None = None


# Components of the season so far that count only as much as they are reliable, like in
# the projection: goals above expected and the penalty balance are mostly noise in a
# part-season (Ville 2026-12-10).
SHRUNK_WHEN_EARNED = ("finishing", "penalties")

# D (Ville 2026-12-10): from this age, this season weighs this many times its usual share.
OLD_NOW_AGE = 35
OLD_NOW_MULT = 2.0


def project(
    history: list[GarRow],
    target: int,
    rel: Reliability,
    sigma_per60: float,
    rate_shift: float = 0.0,
    current: GarRow | None = None,
    progress: float = 0.0,
    old: bool = False,
    old_toi_pace: bool = False,
) -> Projection | None:
    """Shrunk per-60 rates from the three seasons before target, times expected ice time.

    rate_shift (GAR per 60) is added on top, as the "aging" component: the aging curve
    and, if accepted, the player's own trend.

    In season (Q1, Ville 2026-12-10): `current` is the target season so far and `progress`
    the share of the league's games played. This season's rates and ice time weigh as much
    as the share of the season played (and only as far as the player has played it).

    C (Ville 2026-12-10): the value and category come from the full-season projection,
    so a player back from injury is judged on what he is expected to do, not on the games
    he missed. The GAR earned so far is reported beside it (realized_gar).

    D (Ville 2026-12-10): for an old player (`old`), this season counts OLD_NOW_MULT times
    as much and is taken as it is, without shrinking it toward the position mean: at his
    age the current season says more about him than his past. Finishing and penalties
    are the exception: they are shrunk like everyone's, so a hot or cold streak of goals
    does not decide an old player's value."""
    by_season = {r.season_id: r for r in history}
    used = []
    for w, sid in zip(SEASON_WEIGHTS, previous_seasons(target), strict=True):
        r = by_season.get(sid)
        if r and r.toi_all_sec > 0:
            used.append((w * min(r.toi_all_sec / FULL_SEASON_TOI_SEC, 1.0), w, r))
    a = min(max(progress, 0.0), 1.0) if current is not None and current.toi_all_sec > 0 else 0.0
    if not used and a == 0.0:
        return None
    pos = (used[0][2] if used else current).position_group
    wsum = sum(w for w, _, _ in used)

    # Expected full-season ice time: plain season weights, so a short season pulls it down.
    toi = (
        sum(base * r.toi_all_sec for _, base, r in used) / sum(base for _, base, _ in used)
        if used
        else 0.0
    )
    # This season's rates weigh as much as the share of it played, but only as far as the
    # player has played it: a few minutes back from injury barely move them.
    now_w = a
    if a > 0.0 and used and toi > 0:
        now_w = min(a, current.toi_all_sec / toi)
    # The interval narrows only as far as this season is actually known, before D's boost.
    known = now_w if a > 0.0 else 0.0
    if old and a > 0.0:
        now_w = min(1.0, OLD_NOW_MULT * now_w)

    def prior_rate(value) -> float:
        return sum(w * per60(value(r), r.toi_all_sec) for w, _, r in used) / wsum if used else 0.0

    def blend(value) -> float:
        prior = prior_rate(value)
        if a == 0.0:
            return prior
        now = per60(value(current), current.toi_all_sec)
        return now if not used else (1 - now_w) * prior + now_w * now

    if a > 0.0:
        pace = current.toi_all_sec / a
        # Ice time is a role, not a noisy rate: it moves with the share of the season.
        # old_toi_pace (candidate): an old player's role follows this season as much as
        # his rates do, so a shrinking role is not hidden by his past ice time. For one
        # back from injury now_w can be below a: games missed then cut his role less.
        pace_w = now_w if old and old_toi_pace else a
        toi = pace if not used else (1 - pace_w) * toi + pace_w * pace
    full_hours = toi / 3600

    rates = {}
    for c in COMPONENTS:
        k = rel.weight.get((pos, c), 0.0)
        mean = rel.mean.get((pos, c), 0.0)
        if old and a > 0.0 and used:
            # D: the past is shrunk as usual, this season is taken as it is.
            past = k * prior_rate(lambda r, c=c: r.components[c]) + (1 - k) * mean
            now = per60(current.components[c], current.toi_all_sec)
            if c in SHRUNK_WHEN_EARNED:
                # Lucky or unlucky goals are shrunk for old players too (Ville 2026-12-10).
                now = k * now + (1 - k) * mean
            rates[c] = (1 - now_w) * past + now_w * now
        else:
            rates[c] = k * blend(lambda r, c=c: r.components[c]) + (1 - k) * mean
    if rate_shift:
        rates["aging"] = rate_shift
    repl_rate = blend(lambda r: r.replacement)
    gar_full = sum(rates.values()) * full_hours - repl_rate * full_hours

    # C: the value is the full-season projection; what is known of this season narrows
    # its interval as far as this season's rates are used.
    comps = {c: v * full_hours for c, v in rates.items()}
    repl = repl_rate * full_hours
    realized = realized_toi = None
    if a > 0.0:
        earned = dict(current.components)
        now_hours = current.toi_all_sec / 3600
        for c in SHRUNK_WHEN_EARNED:
            k = rel.weight.get((pos, c), 0.0)
            earned[c] = k * earned[c] + (1 - k) * rel.mean.get((pos, c), 0.0) * now_hours
        realized = sum(earned[c] for c in COMPONENTS) - current.replacement
        realized_toi = current.toi_all_sec
    gar = gar_full
    spread_hours = full_hours * (1 - known)
    half = Z90 * sigma_per60 * spread_hours
    half50 = Z50 * sigma_per60 * spread_hours
    return Projection(
        player_id=(used[0][2] if used else current).player_id,
        target=target,
        position_group=pos,
        toi_sec=round(full_hours * 3600, 1),
        components={c: round(v, 3) for c, v in comps.items()},
        replacement=round(repl, 3),
        gar=round(gar, 3),
        gar_low=round(gar - half, 3),
        gar_high=round(gar + half, 3),
        gar_low50=round(gar - half50, 3),
        gar_high50=round(gar + half50, 3),
        realized_gar=round(realized, 3) if realized is not None else None,
        realized_toi_sec=round(realized_toi, 1) if realized_toi is not None else None,
        gar_full=round(gar_full, 3),
        realized_components=(
            {c: round(earned[c], 3) for c in COMPONENTS} | {"replacement": -current.replacement}
            if a > 0.0
            else None
        ),
    )


# "This season" view (Ville 2026-12-10): only this season's own play, at its pace for the
# full season, against this season's cap hit. Shown once the player has played at least
# this share of his expected full-season ice time; before that it is "Too early".
MIN_SEASON_SHARE = 0.25


def season_projection(
    p: Projection, progress: float, sigma_per60: float, noise_k: float | None = None
) -> Projection | None:
    """This season's GAR so far scaled to the full season, with no history.

    The interval covers the unplayed share of the season (1 - progress), and the rate
    behind it is read from the played share alone, so it widens by 1/sqrt(progress):
    a third of a season says less than a projection built on three seasons. Without
    that, a defenceman's small, noisy part-season GAR read as confident Dead money.

    noise_k (candidate "season_noise", Q3 2026-12-10): the sd of a one-hour GAR rate,
    fitted from consecutive seasons (backtest.rate_noise). The rate read from the played
    hours h = p*H has sd k/sqrt(h); carried over the unplayed H(1-p), plus that part's own
    noise, the season total's sd is k * sqrt(H * (1 - p) / p). It covers sampling noise
    only (a real change of form within the season is not in it), so it is a floor."""
    if (
        p.realized_gar is None
        or p.realized_toi_sec is None
        or p.realized_components is None
        or not 0.0 < progress <= 1.0
        or p.realized_toi_sec < MIN_SEASON_SHARE * p.toi_sec
    ):
        return None
    scale = 1.0 / progress
    hours = p.realized_toi_sec * scale / 3600
    gar = p.realized_gar * scale
    comps = {c: v * scale for c, v in p.realized_components.items() if c != "replacement"}
    repl = -p.realized_components.get("replacement", 0.0) * scale
    if noise_k:
        spread = noise_k * (hours * (1 - progress) / progress) ** 0.5
    else:
        spread = sigma_per60 * hours * (1 - progress) / progress**0.5
    half = Z90 * spread
    half50 = Z50 * spread
    return Projection(
        player_id=p.player_id,
        target=p.target,
        position_group=p.position_group,
        toi_sec=round(hours * 3600, 1),
        components={c: round(v, 3) for c, v in comps.items()},
        replacement=round(repl, 3),
        gar=round(gar, 3),
        gar_low=round(gar - half, 3),
        gar_high=round(gar + half, 3),
        gar_low50=round(gar - half50, 3),
        gar_high50=round(gar + half50, 3),
        realized_gar=p.realized_gar,
        realized_toi_sec=p.realized_toi_sec,
    )


@dataclass(frozen=True)
class MarketSample:
    projected_gar: float
    is_rfa: bool
    cap_pct_above_min: float  # (cap hit - league minimum) / cap, at signing
    position_group: str = "F"
    youth: float = 0.0  # years under YOUTH_AGE at signing (0 for older players)
    role: Role = Role()  # his job at signing; only read by a fit with_role


YOUTH_AGE = 26  # teams pay young players for growth the projection cannot see yet


@dataclass(frozen=True)
class Market:
    price_pct: float  # share of the cap paid per goal above replacement (UFA)
    rfa_discount_pct: float  # share of the cap an RFA deal saves (usually negative)
    n: int
    youth_pct: float = 0.0  # share of the cap paid per year under YOUTH_AGE
    # Candidate "position_base" (Ville 2026-12-10): a share of the cap paid for the role,
    # whatever the GAR (an intercept). 0 = the line goes through the minimum.
    base_pct: float = 0.0
    # Defencemen (role.py): share of the cap paid per hour of the job.
    ev_pct: float = 0.0
    sh_pct: float = 0.0
    # One player's job at those prices, set by for_role; part of what he is worth.
    role_pct: float = 0.0
    role_sd_pct: float = 0.0  # how far off that forecast typically is

    def for_role(self, role: Role | None, sd_pct: float = 0.0) -> Market:
        """This market as it prices one player's season."""
        pct = self.ev_pct * role.ev + self.sh_pct * role.sh if role else 0.0
        return replace(self, role_pct=pct, role_sd_pct=sd_pct)

    @property
    def role_goals(self) -> float:
        """The job in goals: the GAR that the league pays the same for."""
        return self.role_pct / self.price_pct if self.price_pct > 0 else 0.0

    def spread(self, gar_sd: float) -> float:
        """The standard error of GAR and job together, in goals. The two are forecast
        apart, and without the job's own error a 90 % range held 73 % of the time
        (defencemen, 2020-21 to 2025-26; 88 % with it)."""
        job = self.role_sd_pct / self.price_pct if self.price_pct > 0 else 0.0
        return hypot(gar_sd, job)


def _solve(a: list[list[float]], b: list[float]) -> list[float] | None:
    """Gaussian elimination for a small square system; None if singular."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            return None
        m[col], m[piv] = m[piv], m[col]
        for r in range(n):
            if r != col:
                f = m[r][col] / m[col][col]
                m[r] = [x - f * y for x, y in zip(m[r], m[col], strict=True)]
    return [m[i][n] / m[i][i] for i in range(n)]


def fit_market(
    samples: list[MarketSample],
    with_youth: bool = False,
    with_base: bool = False,
    with_role: bool = False,
) -> Market:
    """Least squares: y = price * gar + rfa * is_rfa [+ youth * years_under_26] [+ base];
    no intercept unless with_base.

    with_base adds an intercept (base_pct): the market pays a defenceman's role something
    whatever his GAR, and forcing the line through the minimum steepened the price per
    goal until the top defencemen read as worth 17 M$.
    with_role adds the hours of the job (role.py). More of the job never lowers a price: a
    term that comes out negative is dropped.
    Terms whose column is all zero (no RFA deals, no young players) are dropped.
    """
    cols = [lambda s: s.projected_gar, lambda s: 1.0 if s.is_rfa else 0.0]
    if with_youth:
        cols.append(lambda s: s.youth)
    else:
        cols.append(lambda s: 0.0)  # keeps the base at index 3
    cols.append(lambda s: 1.0 if with_base else 0.0)
    if with_role:
        cols += [lambda s: s.role.ev, lambda s: s.role.sh]
    keep = [i for i, f in enumerate(cols) if any(f(s) for s in samples)]
    if 0 not in keep:
        return Market(0.0, 0.0, len(samples))
    return _fit(samples, cols, keep)


def _fit(samples: list[MarketSample], cols: list, keep: list[int]) -> Market:
    xs = [[cols[i](s) for i in keep] for s in samples]
    ys = [s.cap_pct_above_min for s in samples]
    k = len(keep)
    ata = [[sum(x[i] * x[j] for x in xs) for j in range(k)] for i in range(k)]
    aty = [sum(x[i] * y for x, y in zip(xs, ys, strict=True)) for i in range(k)]
    sol = _solve(ata, aty)
    if sol is None:  # degenerate: price only
        sxx = sum(s.projected_gar**2 for s in samples)
        sxy = sum(s.projected_gar * s.cap_pct_above_min for s in samples)
        return Market(sxy / sxx if sxx else 0.0, 0.0, len(samples))
    coef = dict(zip(keep, sol, strict=True))
    negative = [i for i in (4, 5) if coef.get(i, 0.0) < 0]
    if negative:
        worst = min(negative, key=lambda i: coef[i])
        return _fit(samples, cols, [i for i in keep if i != worst])
    return Market(
        coef.get(0, 0.0), coef.get(1, 0.0), len(samples), *(coef.get(i, 0.0) for i in range(2, 6))
    )


# The CBA caps one player's cap hit at 20 % of the upper limit.
MAX_CONTRACT_SHARE = 0.20


def dollars(gar: float, cap: float, min_salary: float, market: Market) -> float:
    """What the league pays a UFA for this GAR: the minimum plus the price per goal (plus
    the role base under the position_base candidate).

    Bounded by what a contract can be (Ville 2026-12-10): no player is worth less than
    the league minimum, nor more than the maximum contract."""
    raw = min_salary + (market.base_pct + market.role_pct + market.price_pct * gar) * cap
    return min(max(raw, min_salary), MAX_CONTRACT_SHARE * cap)


@dataclass(frozen=True)
class Valuation:
    value: float
    value_low: float
    value_high: float
    value_low50: float
    value_high50: float
    surplus: float
    category: str
    rfa_saving: float | None  # what the RFA status saved, for RFA deals
    factors: list[tuple[str, float]]  # top components by size, goals


# Dead money needs the value to be at least this likely at or below replacement level
# (Ville 2026-12-10). A defenceman's season GAR is a small number, so early-season noise
# alone pushed many below zero; the probability asks for more than a point estimate.
DEAD_MONEY_MIN_PROB = 0.60


def prob_below_replacement(p: Projection, market: Market | None = None) -> float:
    """P(GAR + job <= 0): normal error with the projection's own spread. The job
    is in `market` (for_role): a coach's top pair is not replaceable for the minimum just
    because GAR cannot see what it does."""
    level = p.gar + (market.role_goals if market else 0.0)
    sd = (p.gar_high50 - p.gar) / Z50
    sd = market.spread(sd) if market else sd
    if sd <= 0:
        return 1.0 if level <= 0 else 0.0
    return NormalDist(level, sd).cdf(0.0)


def category(
    cap_hit: float,
    gar: float,
    low: float,
    high: float,
    min_salary: float,
    prob_dead: float | None = None,
) -> str:
    """prob_dead: P(GAR <= 0). Without it the point estimate decides (gar <= 0)."""
    dead = gar <= 0 if prob_dead is None else prob_dead >= DEAD_MONEY_MIN_PROB
    if dead and cap_hit > 2 * min_salary:
        return "Dead money"
    if low > cap_hit:
        return "Bargain"
    if high < cap_hit:
        return "Overpay"
    return "Fair"


def top_factors(parts: dict[str, float], n: int) -> list[tuple[str, float]]:
    """The n largest by size. A defenceman's job is always among them: the site's text needs
    it to tell where the value of one with little GAR comes from."""
    ranked = sorted(parts.items(), key=lambda kv: abs(kv[1]), reverse=True)
    top = ranked[:n]
    if "role" in parts and all(k != "role" for k, _ in top):
        top[-1:] = [("role", parts["role"])]
    return top


def value_contract(
    p: Projection,
    cap_hit: float,
    signing_status: str,
    cap: float,
    min_salary: float,
    market: Market,
    n_factors: int = 4,
) -> Valuation:
    v = dollars(p.gar, cap, min_salary, market)
    ends = (p.gar_low, p.gar_high, p.gar_low50, p.gar_high50)
    if market.role_sd_pct:
        sd = market.spread((p.gar_high50 - p.gar) / Z50)
        ends = tuple(p.gar + z * sd for z in (-Z90, Z90, -Z50, Z50))
    lo, hi, lo50, hi50 = (dollars(g, cap, min_salary, market) for g in ends)
    parts = dict(p.components)
    parts["replacement"] = -p.replacement
    if market.role_pct:
        parts["role"] = market.role_goals
    factors = top_factors(parts, n_factors)
    return Valuation(
        value=round(v),
        value_low=round(lo),
        value_high=round(hi),
        value_low50=round(lo50),
        value_high50=round(hi50),
        surplus=round(v - cap_hit),
        category=category(
            cap_hit,
            p.gar,
            lo50,
            hi50,
            min_salary,
            prob_below_replacement(p, market),
        ),
        rfa_saving=round(-market.rfa_discount_pct * cap) if signing_status == "RFA" else None,
        factors=[(k, round(g, 2)) for k, g in factors],
    )


# Position-relative categories (Ville chose this rule 2026-12-09; the default).
# A defenceman's goal costs far more than a forward's, so the same GAR uncertainty gives
# a much wider dollar interval and the 50 % rule almost never calls a D a bargain.
# Here each position is ranked against itself: Bargain if the surplus is in the
# position's top RELATIVE_SHARE, at least GOOD_VALUE_MIN_SURPLUS, and the contract is at
# least RELATIVE_MIN_PROB likely to be worth more than the cap hit; Overpay mirrors it at the bottom. Dead money is kept.
RELATIVE_SHARE = 0.10
RELATIVE_MIN_PROB = 0.60
# E (Ville 2026-12-10): a clear surplus outside the position's top 10 % is "Good value".
# The same floor also applies to Bargain (Ville 2026-12-10).
GOOD_VALUE_MIN_SURPLUS = 2_000_000


def prob_worth_cap_hit(
    p: Projection, cap_hit: float, cap: float, min_salary: float, market: Market
) -> float:
    """P(value > cap hit): normal GAR error with the projection's own spread."""
    if market.price_pct <= 0:
        return 0.5
    paid = (market.base_pct + market.role_pct) * cap
    need = (cap_hit - min_salary - paid) / (market.price_pct * cap)
    sd = market.spread((p.gar_high50 - p.gar) / Z50)
    if sd <= 0:
        return 1.0 if p.gar > need else 0.0
    return 1 - NormalDist(p.gar, sd).cdf(need)


def _quantile(xs: list[float], q: float) -> float:
    s = sorted(xs)
    i = q * (len(s) - 1)
    lo = int(i)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (i - lo)


def relative_categories(
    items: list[tuple[str, float, float, Valuation]],
) -> list[Valuation]:
    """items: (position_group, prob_better, cap_hit, valuation). Returns new valuations."""
    by_pos: dict[str, list[float]] = {}
    for pos, _, _, v in items:
        by_pos.setdefault(pos, []).append(v.surplus)
    out = []
    for pos, prob, _cap_hit, v in items:
        if v.category == "Dead money":
            out.append(v)
            continue
        top = _quantile(by_pos[pos], 1 - RELATIVE_SHARE)
        bottom = _quantile(by_pos[pos], RELATIVE_SHARE)
        cat = "Fair"
        # Ville 2026-12-10: a Bargain also clears the Good value floor, so a cheap
        # defenceman at the top of a low distribution (+0.9 M$) is not called a Bargain.
        if v.surplus >= GOOD_VALUE_MIN_SURPLUS and v.surplus >= top and prob >= RELATIVE_MIN_PROB:
            cat = "Bargain"
        elif v.surplus >= GOOD_VALUE_MIN_SURPLUS and prob >= RELATIVE_MIN_PROB:
            cat = "Good value"
        elif v.surplus < 0 and v.surplus <= bottom and 1 - prob >= RELATIVE_MIN_PROB:
            cat = "Overpay"
        out.append(replace(v, category=cat))
    return out


# "Contract so far" view (Ville 2026-12-10): only the seasons played under this
# contract, as they happened, with no projection. Each season is priced at its own cap
# and minimum with today's price per goal; the season under way counts by its share.
@dataclass(frozen=True)
class ToDate:
    gar: float  # GAR earned under the contract
    value: float  # what the league would have paid for it, $
    cap_paid: float  # cap hit charged over the same seasons, $
    seasons: float  # completed seasons + the share of this one
    components: dict[str, float]
    role: float = 0.0  # a defenceman's job over the same seasons, in goals

    @property
    def surplus(self) -> float:
        return self.value - self.cap_paid

    @property
    def gar_per_season(self) -> float:
        return self.gar / self.seasons if self.seasons else 0.0

    @property
    def level_per_season(self) -> float:
        return (self.gar + self.role) / self.seasons if self.seasons else 0.0


def contract_to_date(
    cap_hit: float,
    past: list[tuple[int, GarRow | None]],
    caps: dict[int, tuple[float, float]],
    market: Market,
    now: Projection | None = None,
    progress: float = 0.0,
    roles: dict[int, Role] | None = None,
) -> ToDate | None:
    """roles: a defenceman's job by season, as played (this season so far, not its pace).
    past: (season, GAR row or None) for each completed season under the contract. A
    season with no NHL row (out injured all year, usually on LTIR, whose cap relief the
    team gets) is left out, value and cap hit alike, like decision C: a player is not
    judged on the games he missed (Barkov 2025-26, eye test 2026-12-10).
    now: the target season's projection, whose realized GAR is the season so far.

    None when no completed season is under the contract yet: then the view would only
    repeat "This season"."""
    past = [(sid, r) for sid, r in past if sid in caps and r is not None]
    if not past:
        return None
    gar = value = paid = seasons = job = 0.0
    roles = roles or {}
    comps: dict[str, float] = {}
    for sid, r in past:
        cap, minimum = caps[sid]
        m = market.for_role(roles.get(sid))
        gar += r.gar
        job += m.role_goals
        value += dollars(r.gar, cap, minimum, m)
        paid += cap_hit
        seasons += 1
        for c, x in r.components.items():
            comps[c] = comps.get(c, 0.0) + x
        comps["replacement"] = comps.get("replacement", 0.0) - r.replacement
    if (
        now is not None
        and now.realized_gar is not None
        and now.realized_components is not None
        and 0.0 < progress < 1.0
        and now.target in caps
    ):
        cap, minimum = caps[now.target]
        role = roles.get(now.target)
        m = market.for_role(role.times(1 / progress) if role else None)
        gar += now.realized_gar
        job += progress * m.role_goals
        value += progress * dollars(now.realized_gar / progress, cap, minimum, m)
        paid += progress * cap_hit
        seasons += progress
        for c, x in now.realized_components.items():
            comps[c] = comps.get(c, 0.0) + x
    return ToDate(gar, value, paid, seasons, comps, job)


# Q2 (Ville 2026-12-10): measured play has no interval, so a season just under replacement
# (Larsson -0.08, Borgen -0.23 GAR) read as Dead money. Dead money needs a clear deficit.
TO_DATE_DEAD_GAR = -1.0


def to_date_valuation(t: ToDate, cap_hit: float, min_salary: float, n_factors: int = 4):
    """A Valuation per season (value and surplus divided by the seasons), so contracts of
    different ages compare on one scale; the category is set by relative_categories.
    It is measured, not projected, so its range is the value itself."""
    per = t.value / t.seasons
    surplus = t.surplus / t.seasons
    parts = t.components | ({"role": t.role} if t.role else {})
    factors = top_factors(parts, n_factors)
    dead = t.level_per_season <= TO_DATE_DEAD_GAR and cap_hit > 2 * min_salary
    return Valuation(
        value=round(per),
        value_low=round(per),
        value_high=round(per),
        value_low50=round(per),
        value_high50=round(per),
        surplus=round(surplus),
        category="Dead money" if dead else "Fair",
        rfa_saving=None,
        factors=[(k, round(g, 2)) for k, g in factors],
    )


# "Whole contract" view (Ville 2026-12-10, the default): the seasons already played under
# the contract as they happened, plus every remaining season (this one included) as
# projected, history and aging curve in, each priced at its own cap. Shown per season.
@dataclass(frozen=True)
class FutureYear:
    season_id: int
    cap: float
    minimum: float
    gar: float  # expected GAR that season
    sd: float  # its standard error, GAR
    role: Role | None = None  # a defenceman's expected job that season
    role_sd_pct: float = 0.0  # its standard error, share of the cap


@dataclass(frozen=True)
class WholeContract:
    gar_per_season: float
    gar_sd: float  # per season; seasons of one player move together, so sds add
    seasons: int
    valuation: Valuation
    prob_worth: float  # P(value per season > cap hit)


def whole_contract(
    cap_hit: float,
    past: ToDate | None,
    future: list[FutureYear],
    market: Market,
    factors: list[tuple[str, float]],
) -> WholeContract | None:
    """past: the completed seasons under the contract (no season under way); future: the
    rest of it from this season on. None when nothing is left to project."""
    if not future:
        return None
    seasons = len(future) + (int(past.seasons) if past else 0)
    gar = (past.gar if past else 0.0) + sum(y.gar for y in future)
    priced = [(y, market.for_role(y.role, y.role_sd_pct)) for y in future]
    job = (past.role if past else 0.0) + sum(m.role_goals for _, m in priced)
    value = (past.value if past else 0.0) + sum(
        dollars(y.gar, y.cap, y.minimum, m) for y, m in priced
    )
    sd_dollars = sum(m.price_pct * y.cap * m.spread(y.sd) for y, m in priced) / seasons
    sd_level = sum(m.spread(y.sd) for y, m in priced) / seasons
    sd_gar = sum(y.sd for y in future) / seasons
    per = value / seasons
    gar_per = gar / seasons
    if sd_dollars > 0:
        prob = 1 - NormalDist(per, sd_dollars).cdf(cap_hit)
    else:
        prob = 1.0 if per > cap_hit else 0.0
    level = (gar + job) / seasons
    prob_dead = NormalDist(level, sd_level).cdf(0.0) if sd_level > 0 else float(level <= 0)
    minimum = future[0].minimum
    dead = prob_dead >= DEAD_MONEY_MIN_PROB and cap_hit > 2 * minimum
    # The range stays within what a contract can be, averaged like the value.
    floor = sum(y.minimum for y in future) / len(future)
    ceiling = sum(MAX_CONTRACT_SHARE * y.cap for y in future) / len(future)
    v = Valuation(
        value=round(per),
        value_low=round(max(per - Z90 * sd_dollars, min(floor, per))),
        value_high=round(min(per + Z90 * sd_dollars, max(ceiling, per))),
        value_low50=round(max(per - Z50 * sd_dollars, min(floor, per))),
        value_high50=round(min(per + Z50 * sd_dollars, max(ceiling, per))),
        surplus=round(per - cap_hit),
        category="Dead money" if dead else "Fair",
        rfa_saving=None,
        factors=factors,
    )
    return WholeContract(round(gar_per, 3), round(sd_gar, 3), seasons, v, prob)
