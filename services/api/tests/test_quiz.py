from datetime import UTC, date, datetime

from nhl_api.quiz import pick, seasons_before, today


def test_a_deal_shows_only_full_seasons_before_it():
    assert seasons_before(date(2024, 7, 1)) == [20232024, 20222023]
    # Signed during 2024-25: that season's totals would include games after the signing.
    assert seasons_before(date(2024, 11, 20)) == [20232024, 20222023]
    assert seasons_before(date(2025, 2, 3)) == [20232024, 20222023]
    assert seasons_before(date(2025, 6, 30)) == [20242025, 20232024]


def test_the_day_turns_after_the_nightly_run():
    assert today(datetime(2026, 12, 27, 7, 59, tzinfo=UTC)) == date(2026, 12, 26)
    assert today(datetime(2026, 12, 27, 8, 0, tzinfo=UTC)) == date(2026, 12, 27)


def test_every_deal_once_before_any_comes_back():
    ids = list(range(1, 28))  # 27 deals: five days and two left over
    lap = [c for n in range(5) for c in pick(ids, n)]
    assert len(lap) == len(set(lap)) == 25
    assert pick(ids, 0) == pick(list(reversed(ids)), 0)  # the same five for everyone
    assert pick(ids, 5) != pick(ids, 0)
    assert len(pick(ids, 5)) == 5
    assert pick([1, 2, 3], 0) == [] and pick(ids, -1) == []
