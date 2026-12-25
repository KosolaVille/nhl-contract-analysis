import numpy as np
import pytest
from nhl_model import bet_model as bm
from nhl_model.bet_model import Quote
from nhl_model.paper_bets import load_model


def test_saved_model_gives_sensible_chances():
    m = load_model()
    x = {"league": 3.1, "xg": 0.0, "goals": 0.0}
    mean = m.mean_goals(x)
    assert 5.8 < mean < 6.8
    assert m.mean_goals(x | {"goals": 0.5}) > mean
    assert m.goals(mean).sum() == pytest.approx(1.0)
    over, push = m.total(mean, 5.5)
    assert 0.5 < over < 0.65 and push == 0.0
    assert m.total(mean, 6.5)[0] < over
    # a whole line can be hit exactly; the rest is split between over and under
    p, push = m.total(mean, 6.0)
    assert push > 0.05 and p * (1 - push) == pytest.approx(m.total(mean, 6.5)[0])


def test_puck_line_follows_the_chance_to_win():
    m = load_model()
    assert m.puck_line(0.7, -1.5) > m.puck_line(0.5, -1.5)
    for p in (0.3, 0.5, 0.7):
        assert m.puck_line(p, -1.5) < p < m.puck_line(p, 1.5)
    with pytest.raises(ValueError):
        m.puck_line(0.5, -2.5)


def test_a_chance_at_one_line_is_turned_to_another():
    m = load_model()
    p = m.total(6.4, 6.5)[0]
    assert m.other_line("total", 6.5, p, 6.0) == pytest.approx(m.total(6.4, 6.0)[0], abs=1e-4)
    p = m.puck_line(0.6, -1.5)
    assert m.other_line("puck_line", -1.5, p, 1.5) == pytest.approx(m.puck_line(0.6, 1.5), abs=1e-4)


def test_fit_finds_what_made_the_data():
    rng = np.random.default_rng(1)
    rows, logits, score = [], [], []
    for _ in range(6000):
        g = rng.normal(0, 0.5)
        rows.append({"league": 3.0, "xg": 0.0, "goals": g})
        z = rng.normal(0, 0.5)
        logits.append(z)
        n = rng.poisson(6.0 * np.exp(0.1 * g))
        home = rng.binomial(n, 1 / (1 + np.exp(-0.4 * z)))
        score.append((home, n - home))
    m = bm.fit(rows, logits, score)
    assert m.coef["goals"] == pytest.approx(0.1, abs=0.03)
    assert m.mean_goals({"league": 3.0, "xg": 0.0, "goals": 0.0}) == pytest.approx(6.0, abs=0.1)
    seen = np.mean([h - a >= 2 for h, a in score])
    assert np.mean([m.puck_line(1 / (1 + np.exp(-z)), -1.5) for z in logits]) == pytest.approx(
        seen, abs=0.01
    )
    again = bm.BetModel.loads(m.dumps())
    assert again.total(6.0, 5.5)[0] == pytest.approx(m.total(6.0, 5.5)[0], abs=1e-3)


def test_the_market_is_the_middle_of_the_books_without_their_margin():
    qs = [Quote("a", 0, 1.90, 1.90), Quote("b", 0, 2.00, 1.80), Quote("c", 0, 1.80, 2.02)]
    m = bm.market(qs)
    assert (m.books, m.p, m.price_a, m.price_b, m.best_a, m.best_b) == (
        3, pytest.approx(0.5), 1.90, 1.90, 2.00, 2.02,
    )  # fmt: skip
    # Regulation-only prices without their draw add up to less than one; a huge margin is an error.
    bad = [Quote("d", 0, 2.4, 3.0), Quote("e", 0, 1.5, 1.5)]
    assert bm.market(qs + bad) == m
    assert bm.market(qs[:2]) is None  # too few books


def test_the_line_most_books_offer_is_used():
    at = {6.5: 3, 6.0: 4, 5.5: 3}
    qs = [Quote(f"b{i}", line, 1.9, 1.9) for line, n in at.items() for i in range(n)]
    assert bm.market(qs).point == 6.0
    assert bm.market(qs, 5.5).point == 5.5
    assert bm.market(qs, 7.0) is None


def test_a_bet_needs_three_per_cent():
    m = bm.Market(0, 5, 0.5, 1.95, 1.95, 2.0, 2.0)
    assert bm.choose(0.52, 0.0, m) == (None, pytest.approx(0.014))
    assert bm.choose(0.54, 0.0, m) == ("a", pytest.approx(0.053))
    assert bm.choose(0.45, 0.0, m) == ("b", pytest.approx(0.0725))
    # money returned on a push earns nothing
    assert bm.choose(0.54, 0.4, m) == ("a", pytest.approx(0.0318))


@pytest.mark.parametrize(
    "kind, point, score, result",
    [
        ("winner", 0, (3, 4), "b"),
        ("puck_line", -1.5, (4, 3), "b"),
        ("puck_line", -1.5, (5, 3), "a"),
        ("puck_line", 1.5, (3, 4), "a"),
        ("total", 6.5, (4, 3), "a"),
        ("total", 6.0, (4, 2), "push"),
        ("total", 6.5, (3, 2), "b"),
    ],
)
def test_outcomes(kind, point, score, result):
    assert bm.outcome(kind, point, *score) == result


def test_profit_in_units():
    assert bm.profit("a", "a", 2.4) == pytest.approx(1.4)
    assert bm.profit("a", "b", 2.4) == -1.0
    assert bm.profit("a", "push", 2.4) == bm.profit("a", "void", 2.4) == 0.0
