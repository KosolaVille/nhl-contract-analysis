from decimal import Decimal
from math import exp, log, sqrt

import pytest
from nhl_api import trade_price as tp


def fit(rows, ridge=3.0):
    """Ridge on standardised inputs, returned in raw units: intercept, then the four slopes."""
    x = [
        [t["points_82"], t["toi_min"], float(t["position"] == "D"), float(t["rental"])]
        for t in rows
    ]
    y = [log(t["total"]) for t in rows]
    n, k = len(rows), 4
    mean = [sum(r[j] for r in x) / n for j in range(k)]
    sd = [sqrt(sum((r[j] - mean[j]) ** 2 for r in x) / n) for j in range(k)]
    z = [[(r[j] - mean[j]) / sd[j] for j in range(k)] for r in x]
    y0 = sum(y) / n
    # Gauss-Jordan on (Z'Z + ridge) b = Z'(y - mean).
    m = [
        [sum(r[i] * r[j] for r in z) + ridge * (i == j) for j in range(k)]
        + [sum(r[i] * (v - y0) for r, v in zip(z, y, strict=True))]
        for i in range(k)
    ]
    for i in range(k):
        m[i] = [v / m[i][i] for v in m[i]]
        for j in range(k):
            if j != i:
                m[j] = [a - m[j][i] * b for a, b in zip(m[j], m[i], strict=True)]
    slopes = [m[i][k] / sd[i] for i in range(k)]
    return [y0 - sum(b * v for b, v in zip(slopes, mean, strict=True)), *slopes]


def predict(b, t):
    x = (1, t["points_82"], t["toi_min"], t["position"] == "D", t["rental"])
    return sum(c * v for c, v in zip(b, x, strict=True))


def test_coefficients_come_from_the_past_trades():
    assert len(tp.past_trades()) == 108
    now = [tp.INTERCEPT, tp.POINTS_82, tp.TOI_MIN, tp.DEFENCE, tp.RENTAL]
    assert fit(tp.past_trades()) == pytest.approx(now, abs=0.002)


def test_each_season_is_estimated_better_than_by_the_average_trade():
    inside = shown = 0
    trades = tp.past_trades()
    for season in sorted({t["season"] for t in trades}):
        train = [t for t in trades if t["season"] != season]
        test = [t for t in trades if t["season"] == season]
        b = fit(train)
        flat = sum(log(t["total"]) for t in train) / len(train)
        miss = [log(t["total"]) - predict(b, t) for t in test]
        assert sum(m * m for m in miss) < 0.7 * sum((log(t["total"]) - flat) ** 2 for t in test)
        inside += sum(log(tp.LOW) <= m <= log(tp.HIGH) for m in miss)
        for t in test:
            mid = exp(predict(b, t))
            shown += tp.step(mid * tp.LOW) <= tp.step(t["total"]) <= tp.step(mid * tp.HIGH)
    assert 0.55 <= inside / len(trades) <= 0.68
    assert 0.75 <= shown / len(trades) <= 0.85  # "eight in ten" on the page


def test_playoff_pull_counts_the_buyers():
    # 2022-23 to 2025-26 playoff teams.
    playoffs = {
        "2022-23": "BOS TOR TBL FLA CAR NJD NYR NYI VGK EDM LAK SEA COL DAL MIN WPG",
        "2023-24": "FLA TBL BOS TOR NYR CAR WSH NYI DAL COL WPG NSH VAN EDM VGK LAK",
        "2024-25": "WSH CAR NJD TOR TBL FLA OTT MTL WPG DAL COL MIN STL VGK EDM LAK",
        "2025-26": "CAR BUF TBL MTL PIT PHI BOS OTT COL DAL MIN VGK EDM ANA UTA LAK",
    }
    for rental, pull in tp.PLAYOFF_PULL.items():
        into = [
            t["to_team"] in playoffs[t["season"]].split()
            for t in tp.past_trades()
            if t["rental"] == rental
        ]
        assert sum(into) / (len(into) - sum(into)) == pytest.approx(pull)


def test_better_players_and_longer_contracts_cost_more():
    base = tp.estimate(40, 16, False, True)
    assert tp.estimate(70, 19, False, True) > 2 * base
    assert tp.estimate(40, 16, False, False) > base
    p = tp.price(40, 16, False, True)
    order = [text for _, text in tp.LADDER]
    assert order.index(p["low"]) < order.index(p["high"])
    assert len({t["player"] for t in p["similar"]}) == 2


def test_his_own_trade_is_not_a_similar_one():
    t = next(t for t in tp.past_trades() if t["player"] == "Justin Faulk")
    args = (t["points_82"], t["toi_min"], True, t["rental"])
    assert tp.similar(*args)[0]["player"] == "Justin Faulk"
    assert "Justin Faulk" not in [x["player"] for x in tp.similar(*args, name="Justin Faulk")]


def test_dear_contract_is_flagged_only_beyond_this_season():
    assert tp.price(40, 16, False, False, Decimal(-3_000_000))["dear_contract"]
    assert not tp.price(40, 16, False, True, Decimal(-3_000_000))["dear_contract"]
    assert not tp.price(40, 16, False, False, None)["dear_contract"]


def test_blend_needs_enough_games():
    assert tp.blend((10, 5, 15.0), None) is None
    points, toi = tp.blend((40, 20, 16.0), (80, 80, 20.0))
    assert points == pytest.approx(82 * 60 / 80)
    assert toi == pytest.approx(18)


def test_fits_prefer_contenders_with_room_and_skip_the_reported():
    playoff = {"SEL": 0.0, "IN": 1.0, "TIGHT": 1.0, "FULL": 1.0, "OUT": 0.0, "REP": 1.0}
    spaces = {k: Decimal(v) for k, v in dict(IN=9, TIGHT=3, FULL=0, OUT=30, REP=9).items()}
    ranks = {t: 1 for t in playoff}
    rows = tp.fits("SEL", Decimal(5), True, playoff, spaces, ranks, ["REP"], n=5)
    assert [(r["team_abbrev"], r["room"]) for r in rows] == [
        ("IN", "full"),
        ("TIGHT", "retained"),
    ]
    # A team out of the playoffs is suggested only for a player with a longer contract.
    longer = tp.fits("SEL", Decimal(5), False, playoff, spaces, ranks, ["REP"], n=5)
    assert longer[-1]["team_abbrev"] == "OUT"
    # Unknown room is not called room.
    unknown = tp.fits("SEL", None, True, playoff, spaces, ranks, [], n=1)
    assert unknown[0]["room"] == "unknown"
    # Need breaks a tie.
    ranks |= {"TIGHT": 6}
    assert (
        tp.fits("SEL", Decimal(1), True, playoff, spaces, ranks, [], n=1)[0]["team_abbrev"]
        == "TIGHT"
    )


def test_teams_already_strong_there_are_not_suggested():
    teams = [f"T{i}" for i in range(1, 33)]
    rows = tp.fits(
        "SEL", None, True, dict.fromkeys(teams, 1.0), {}, {t: int(t[1:]) for t in teams}, [], n=32
    )
    assert min(r["rank"] for r in rows) == 9


def test_scale_steps_land_on_their_own_label():
    points = [s["points"] for s in tp.scale()]
    assert [tp.step(p) for p in points] == list(range(len(tp.LADDER)))
