"""5v5 RAPM from stored game feeds: the full path from tables to model.skater_rapm."""

from __future__ import annotations

import random

import psycopg
from nhl_ingest import repository as ingest_repo
from nhl_ingest.gamefeeds import MoneyPuckShot, PbpEvent, Shift
from nhl_model.cli import _run_rapm
from nhl_model.repository import load_rapm
from psycopg.rows import dict_row

SEASON = 20242025
HOME, AWAY = 10, 6
STAR = 300  # a home forward who drives play


def _load_games(conn, n_games=30, seed=3):
    rng = random.Random(seed)
    roster = {HOME: list(range(300, 318)), AWAY: list(range(400, 418))}
    conn.execute(
        "INSERT INTO core.moneypuck_goalie_season (player_id, season_id, game_type, situation,"
        " data) VALUES (1, %s, 2, 'all', '{}'), (2, %s, 2, 'all', '{}')",
        (SEASON, SEASON),
    )
    shot_id = 0
    all_shots = []
    for g in range(n_games):
        gid = 2024020001 + g
        shifts, shots = [], []
        events = [PbpEvent(gid, 1, 1, 1, 0, "faceoff", HOME, "N", "1551", None, None)]
        for period in (1, 2, 3):
            shifts += [Shift(gid, 1, HOME, period, (period - 1) * 1200, period * 1200)]
            shifts += [Shift(gid, 2, AWAY, period, (period - 1) * 1200, period * 1200)]
            t = (period - 1) * 1200
            while t < period * 1200:
                dur = min(40, period * 1200 - t)
                on = {
                    team: rng.sample(ps[:12], 3) + rng.sample(ps[12:], 2)
                    for team, ps in roster.items()
                }
                for team, ps in on.items():
                    shifts += [Shift(gid, p, team, period, t, t + dur) for p in ps]
                for team in (HOME, AWAY):
                    xg = (2.0 + (1.5 if STAR in on[team] else 0.0)) * dur / 3600
                    shot_id += 1
                    shots.append(
                        MoneyPuckShot(
                            SEASON, gid, shot_id, 2, period, t + dur // 2, "SHOT",
                            "TOR" if team == HOME else "BOS", team == HOME, 5, 5, xg, None,
                            False, 0, 0,
                        )
                    )  # fmt: skip
                t += dur
        ingest_repo.replace_game_feed(conn, gid, SEASON, 2, HOME, AWAY, shifts, events, "ok")
        all_shots += shots
    ingest_repo.replace_moneypuck_shots(conn, SEASON, {2}, all_shots)
    conn.commit()


def test_rapm_fits_and_saves_a_season(make_database, capsys):
    url = make_database()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        _load_games(conn)
        _run_rapm(conn, [SEASON], None)
        out = capsys.readouterr().out
        assert "rapm 20242025: 30 games" in out
        rapm = load_rapm(conn)[SEASON]
        assert 1 not in rapm and 2 not in rapm  # goalies left out
        assert len(rapm) == 36
        best = max(rapm, key=lambda p: rapm[p][0])
        assert best == STAR
        build = conn.execute("SELECT * FROM model.rapm_build").fetchone()
        assert build["games"] == 30 and build["diagnostics"]["shots_unmatched"] == 0
