"""Lines worked out from shifts, and the best lineup."""

from itertools import combinations

from nhl_api import lineups as lu
from nhl_api.lineups import Skater


def together(*groups):
    return {lu.pair(a, b): 600.0 for g in groups for a, b in combinations(g, 2)}


def test_shared_time_counts_only_five_on_five_with_both_goalies():
    home, away = [1, 2, 3, 4, 5], [11, 12, 13, 14, 15]
    shifts = [(p, 1, 0, 100) for p in [*home, 90]] + [(p, 2, 0, 100) for p in away[1:]]
    shifts += [(91, 2, 0, 80)]  # the away goalie leaves for the last 20 seconds
    shifts += [(11, 2, 30, 100)]  # away is a man short for 30 seconds
    shared = lu.shared_time(shifts, {90, 91})
    assert shared[(1, 2)] == 50  # 30-80
    assert shared[(11, 12)] == 50
    assert not any(90 in p or 91 in p for p in shared)


def test_players_who_change_at_the_same_second_do_not_overlap():
    shifts = [(p, 1, 0, 60) for p in (2, 3, 4, 5, 90)] + [(p, 2, 0, 60) for p in (12, 13, 14, 15, 16, 91)]  # fmt: skip
    shifts += [(1, 1, 0, 40), (6, 1, 40, 60)]
    shared = lu.shared_time(shifts, {90, 91})
    assert (1, 6) not in shared
    assert shared[(1, 2)] == 40 and shared[(2, 6)] == 20


def test_split_finds_the_lines_and_leaves_the_odd_players_over():
    lines = [[1, 5, 9], [2, 6, 10], [3, 7, 11], [4, 8]]
    got = lu.split(list(range(1, 12)), 3, together(*lines))
    assert sorted(sorted(g) for g in got) == sorted(lines)
    assert sorted(map(sorted, lu.split([1, 2, 3], 2, together([1, 3])))) == [[1, 3], [2]]


def test_split_works_without_any_shared_time():
    assert sorted(len(g) for g in lu.split(list(range(12)), 3, {})) == [3, 3, 3, 3]


def test_newer_games_count_more():
    assert lu.recent_time([{(1, 2): 100}, {(1, 2): 100, (1, 3): 100}]) == {(1, 2): 160, (1, 3): 60}


def test_the_centre_is_the_one_who_takes_the_faceoffs():
    line = [Skater(1, "C", draws=1.0), Skater(2, "L", draws=14.0), Skater(3, "R", draws=0.2)]
    assert lu.seat_line(line) == [("LW", 1), ("C", 2), ("RW", 3)]
    # no faceoff data: the listed centre
    assert lu.seat_line([Skater(1, "L"), Skater(2, "C"), Skater(3, "R")])[1] == ("C", 2)


def test_two_left_wings_share_the_sides():
    line = [Skater(1, "L", rank=5), Skater(2, "C"), Skater(3, "L", rank=9)]
    assert lu.seat_line(line) == [("LW", 3), ("C", 2), ("RW", 1)]


def test_pairs_go_by_the_hand():
    assert lu.seat_pair([Skater(1, "D", "R"), Skater(2, "D", "L")]) == [("LD", 2), ("RD", 1)]
    assert lu.seat_pair([Skater(1, "D", "R")]) == [("RD", 1)]


def test_played_lines_are_ordered_by_ice_time_with_the_odd_ones_last():
    fwd = [Skater(i, "LCR"[i % 3], rank=2000 if i >= 6 else 600) for i in range(9)]
    extra = Skater(20, "L", rank=5000)
    dee = [Skater(30 + i, "D", "LR"[i % 2], rank=900 + i * 10) for i in range(6)]
    pairs = [(30, 31), (32, 33), (34, 35)]
    lines, got = lu.played_lines(
        [*fwd, extra, *dee], together((0, 1, 2), (3, 4, 5), (6, 7, 8), *pairs)
    )
    assert {p for _, p in lines[0]} == {6, 7, 8}
    assert lines[-1] == [("C", 20)]
    assert [[p for _, p in g] for g in got] == [[34, 35], [32, 33], [30, 31]]


def test_without_shared_time_the_lines_go_by_ice_time():
    toi = [600, 1200, 700, 1300, 650, 1250, 900, 800, 1100, 750, 1000, 950]
    fwd = [Skater(i, "LCR"[i % 3], rank=t) for i, t in enumerate(toi)]
    dee = [Skater(20 + i, "D", rank=t) for i, t in enumerate([900, 1500, 1000, 1400, 800, 1300])]
    lines, pairs = lu.played_lines([*fwd, *dee], {})
    got = [sorted((toi[p] for _, p in line), reverse=True) for line in lines]
    assert got == [[1300, 1250, 1200], [1100, 1000, 950], [900, 800, 750], [700, 650, 600]]
    assert [{p for _, p in g} for g in pairs] == [{21, 23}, {25, 22}, {20, 24}]


def test_estimate_uses_last_season_when_he_has_not_played():
    assert lu.estimated_gar(None, (20.0, 90_000.0), 1200.0) > 5
    assert lu.estimated_gar(None, None, 1200.0) is None
    assert lu.value_at(5.0, [(4.9, 5e6), (5.2, 6e6), (5.0, 4e6), (20.0, 15e6)]) == 5.5e6


def full_team():
    wings = [Skater(i, "LR"[i % 2], draws=0.5, rank=100 - i) for i in range(10)]
    centres = [Skater(20 + i, "C", draws=12.0, rank=50 - i) for i in range(5)]
    dee = [Skater(40 + i, "D", "LR"[i % 2], rank=100 - i) for i in range(8)]
    return wings, centres, dee


def test_best_lineup_takes_the_highest_ranked_and_four_centres():
    wings, centres, dee = full_team()
    lines, pairs = lu.best_lines([*wings, *centres, *dee])
    assert [line[1] for line in lines] == [("C", 20), ("C", 21), ("C", 22), ("C", 23)]
    assert lines[0] == [("LW", 0), ("C", 20), ("RW", 1)]
    assert {p for line in lines for _, p in line} == {*range(8), 20, 21, 22, 23}
    assert pairs == [[("LD", 40), ("RD", 41)], [("LD", 42), ("RD", 43)], [("LD", 44), ("RD", 45)]]


def test_a_fifth_good_centre_plays_the_wing():
    wings, centres, dee = full_team()
    centres = [Skater(20 + i, "C", draws=12.0, rank=150 - i) for i in range(4)]
    star = Skater(30, "C", draws=6.0, rank=200)
    lines, _ = lu.best_lines([*wings, *centres, star, *dee])
    slots = {pid: slot for line in lines for slot, pid in line}
    assert slots[30] in ("LW", "RW") and len(slots) == 12


def test_one_sided_teams_still_fill_every_place():
    fwd = [Skater(i, "L", rank=i) for i in range(12)]
    dee = [Skater(50 + i, "D", "L", rank=i) for i in range(6)]
    lines, pairs = lu.best_lines([*fwd, *dee])
    assert [len(x) for x in lines] == [3, 3, 3, 3] and [len(x) for x in pairs] == [2, 2, 2]


def test_a_short_roster_does_not_break():
    assert lu.best_lines([]) == ([], [])
    lines, pairs = lu.best_lines([Skater(1, "C"), Skater(2, "D")])
    assert lines == [[("C", 1)]] and pairs == [[("LD", 2)]]
