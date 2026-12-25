"""Reported contract talks: a refused offer is a floor under the likely price."""

from datetime import date

import pytest
from nhl_model.talks import Talks, load_talks, within

CEILING = 22.7e6


def talks(refused, asked=None, years=None):
    return Talks(refused, asked, years, date(2026, 12, 1), [])


def test_the_guess_ends_up_between_the_offer_and_the_ask():
    r = within(15.5e6, talks(15e6, 20e6), CEILING)
    assert 15e6 < r.low < r.mean < r.high < 20e6
    assert 16.5e6 < r.mean < 17.5e6


def test_a_refused_offer_far_below_the_guess_changes_nothing():
    assert within(10e6, talks(4e6), CEILING).mean == pytest.approx(10e6, rel=0.01)


def test_a_higher_guess_or_offer_gives_a_higher_price():
    base = within(15e6, talks(15e6), CEILING).mean
    assert within(18e6, talks(15e6), CEILING).mean > base
    assert within(15e6, talks(17e6), CEILING).mean > base


def test_never_above_the_maximum_contract():
    assert within(20e6, talks(21e6, 30e6), CEILING).high <= CEILING
    assert within(20e6, talks(CEILING), CEILING).mean == CEILING


def test_a_guess_far_off_ends_at_the_nearest_end():
    said = talks(15e6, 20e6)
    got = [within(g * 1e6, said, CEILING).mean for g in (2, 4, 5.5, 6, 8, 12, 18, 22, 60, 90)]
    assert got == sorted(got)
    assert (got[0], got[-1]) == (15e6, 20e6)


def test_the_committed_file():
    got = load_talks(20272028)
    assert got and load_talks(20262027) == {}
    for t in got.values():
        assert 0.775e6 < t.refused < CEILING
        assert t.asked is None or t.asked > t.refused
        assert t.years is None or 1 <= t.years <= 7
        assert t.sources and all(s["url"].startswith("https://") for s in t.sources)
