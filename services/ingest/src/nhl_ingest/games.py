"""Game-level loads for RAPM: NHL shift charts + play-by-play per game, and MoneyPuck shot
data and lines per season (Ville 2026-12-10).

`run_game_feeds` is resumable: games already loaded ('ok') are skipped, each game is
committed on its own, and a failed game is recorded and retried on the next run. A full
backfill from 2015-16 is about 15,000 games and two requests each: a few hours.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Protocol

import psycopg

from nhl_ingest import gamefeeds as gf
from nhl_ingest import repository as repo
from nhl_ingest.backfill import _finish
from nhl_ingest.client import NhlSource
from nhl_ingest.pipeline import IngestResult

log = logging.getLogger("nhl.ingest.games")

MAX_CONSECUTIVE_FAILURES = 15  # stop a season rather than hammer a broken endpoint


class BytesSource(Protocol):
    def get_text(self, path: str) -> str: ...
    def get_bytes(self, url: str) -> bytes: ...


def run_game_feeds(
    conn: psycopg.Connection,
    stats: NhlSource,
    web: NhlSource,
    seasons: list[int],
    game_type: int = 2,
    today: date | None = None,
    limit: int | None = None,
    retry: bool = False,
) -> IngestResult:
    """stats answers api.nhle.com paths (shift charts); web answers api-web.nhle.com
    paths (schedule, play-by-play). limit caps the games per season (for a test run).
    Failed games are retried on every run; games without (whole) data only with retry."""
    today = today or date.today()
    run_id = repo.start_run(
        conn, "game_feeds", {"seasons": seasons, "game_type": game_type, "limit": limit}
    )
    result = IngestResult(run_id=run_id, status="running")
    for season_id in seasons:
        try:
            games = season_games(web, season_id)
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"game list {season_id}: {exc}")
            log.exception("game list %s failed", season_id)
            continue
        done = repo.loaded_game_ids(conn, season_id, game_type, include_missing=not retry)
        todo = [
            g
            for g in games
            if g.game_id not in done
            and g.game_type == game_type
            and (g.game_date is None or g.game_date < today.isoformat())
        ]
        if limit is not None:
            todo = todo[:limit]
        log.info("%s: %d games, %d loaded, %d to load", season_id, len(games), len(done), len(todo))
        failures = 0
        for i, g in enumerate(todo, 1):
            status = _load_game(conn, stats, web, g, result)
            failures = failures + 1 if status == "failed" else 0
            if failures >= MAX_CONSECUTIVE_FAILURES:
                result.errors.append(f"{season_id}: {failures} failures in a row, season stopped")
                break
            if i % 100 == 0:
                log.info("%s: %d/%d games", season_id, i, len(todo))
    return _finish_games(conn, result)


def _finish_games(conn: psycopg.Connection, result: IngestResult) -> IngestResult:
    """Like _finish, but failed games do not count as loaded data."""
    loaded = sum(v for k, v in result.stats.items() if k != "games_failed")
    if result.errors and loaded == 0:
        result.status = "failed"
        repo.finish_run(
            conn, result.run_id, "failed", dict(result.stats), "\n".join(result.errors[:20])
        )
        return result
    return _finish(conn, result)


MAX_SCHEDULE_WEEKS = 70


def season_games(web: NhlSource, season_id: int) -> list[gf.GameRef]:
    """Every game of the season, from the weekly schedule (week by week, following
    nextStartDate until the season window ends)."""
    day, last = gf.season_window(season_id)
    seen: dict[int, gf.GameRef] = {}
    for _ in range(MAX_SCHEDULE_WEEKS):
        week = gf.parse_schedule_week(web.get(gf.schedule_endpoint(day)).data)
        for g in week.games:
            if g.season_id == season_id:
                seen[g.game_id] = g
        if not week.next_start or week.next_start <= day or week.next_start > last:
            break
        day = week.next_start
    else:
        raise ValueError(f"schedule for {season_id} not done after {MAX_SCHEDULE_WEEKS} pages")
    if not seen:
        raise ValueError(f"no games in the schedule for {season_id}")
    return sorted(seen.values(), key=lambda g: g.game_id)


def _load_game(
    conn: psycopg.Connection, stats: NhlSource, web: NhlSource, g: gf.GameRef, result
) -> str:
    try:
        shifts = gf.parse_shifts(stats.get(gf.shifts_endpoint(g.game_id)).data, g.game_id)
        pbp = gf.parse_pbp(web.get(gf.pbp_endpoint(g.game_id)).data, g.game_id)
        home = pbp.home_team_id or g.home_team_id
        away = pbp.away_team_id or g.away_team_id
        problem = gf.shift_problem(shifts, (home, away))
        status = "no_shifts" if problem else ("ok" if pbp.events else "no_plays")
        repo.replace_game_feed(
            conn, g.game_id, g.season_id, g.game_type, home, away, shifts, pbp.events,
            status, problem,
        )  # fmt: skip
        conn.commit()
        result.stats[f"games_{status}"] += 1
        result.stats["shift_rows"] += len(shifts)
        result.stats["event_rows"] += len(pbp.events)
        return status
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        try:
            repo.mark_game_feed(
                conn, g.game_id, g.season_id, g.game_type, g.home_team_id, g.away_team_id,
                "failed", note=str(exc)[:500],
            )  # fmt: skip
            conn.commit()
        except Exception:  # noqa: BLE001 - e.g. a dropped connection; the loop decides
            log.exception("could not record the failure of game %s", g.game_id)
            conn.rollback()
        result.stats["games_failed"] += 1
        result.errors.append(f"game {g.game_id}: {exc}")
        log.warning("game %s failed: %s", g.game_id, exc)
        return "failed"


def run_moneypuck_shots(
    conn: psycopg.Connection, source: BytesSource, start_years: list[int], playoffs: bool = False
) -> IngestResult:
    """Download shots_YYYY.zip per season and replace that season's shots."""
    run_id = repo.start_run(
        conn, "moneypuck_shots", {"start_years": start_years, "playoffs": playoffs}
    )
    result = IngestResult(run_id=run_id, status="running")
    for year in start_years:
        url = gf.moneypuck_shots_url(year)
        try:
            shots = gf.parse_moneypuck_shots(
                gf.csv_from_zip(source.get_bytes(url)), regular_only=not playoffs
            )
            if not shots:
                raise ValueError("no shots parsed; the season was left as it was")
            season_id = year * 10000 + year + 1
            n = repo.replace_moneypuck_shots(conn, season_id, {2, 3} if playoffs else {2}, shots)
            conn.commit()
            result.stats["shots"] += n
            result.stats["files"] += 1
            log.info("%s: %d shots", url, n)
        except Exception as exc:  # noqa: BLE001
            conn.rollback()
            result.errors.append(f"{url}: {exc}")
            log.exception("%s failed", url)
    return _finish(conn, result)


def run_moneypuck_lines(
    conn: psycopg.Connection, source: BytesSource, start_years: list[int], playoffs: bool = False
) -> IngestResult:
    run_id = repo.start_run(
        conn, "moneypuck_lines", {"start_years": start_years, "playoffs": playoffs}
    )
    result = IngestResult(run_id=run_id, status="running")
    game_type = 3 if playoffs else 2
    for year in start_years:
        path = gf.moneypuck_lines_path(year, playoffs)
        try:
            rows = gf.parse_moneypuck_lines(source.get_text(path), game_type)
            if not rows:
                raise ValueError("no lines parsed")
            result.stats["lines"] += repo.upsert_report_rows(conn, rows)
            conn.commit()
            result.stats["files"] += 1
            log.info("%s: %d rows", path, len(rows))
        except Exception as exc:  # noqa: BLE001
            conn.rollback()
            result.errors.append(f"{path}: {exc}")
            log.exception("%s failed", path)
    return _finish(conn, result)
