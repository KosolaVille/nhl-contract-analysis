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


OLD = datetime(2026, 12, 1, tzinfo=UTC)


def test_every_deal_once_before_any_comes_back():
    pool = {c: OLD for c in range(1, 28)}  # 27 deals: five days and two left over
    lap = [c for n in range(5) for c in pick(pool, n)]
    assert len(lap) == len(set(lap)) == 25
    assert pick(pool, 0) == pick(dict(reversed(pool.items())), 0)  # the same five for everyone
    assert pick(pool, 5) != pick(pool, 0)
    assert len(pick(pool, 5)) == 5
    assert pick({1: OLD, 2: OLD}, 0) == [] and pick(pool, -1) == []


def test_a_new_deal_changes_no_earlier_day():
    pool = {c: OLD for c in range(1, 28)}
    days = [pick(pool, n) for n in range(12)]
    # Saved on the morning of the ninth day: it can come up from the tenth on.
    more = pool | {c: datetime(2027, 1, 3, 6, 0, tzinfo=UTC) for c in range(100, 140)}
    assert [pick(more, n) for n in range(9)] == days[:9]
    assert {c for n in range(9, 20) for c in pick(more, n)} & set(range(100, 140))


def test_the_game_starts_when_there_are_enough_deals():
    later = datetime(2026, 12, 27, 9, 0, tzinfo=UTC)
    pool = {1: OLD, 2: OLD, 3: later, 4: later, 5: later}
    assert pick(pool, 2) == [] and sorted(pick(pool, 3)) == [1, 2, 3, 4, 5]
