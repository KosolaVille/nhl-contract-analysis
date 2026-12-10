"""Season-level backfills: NHL stats REST reports and MoneyPuck season summaries.

Both are idempotent: rerunning a season overwrites its rows. Each season and report is
committed on its own, so one failure leaves the rest loaded and marks the run 'partial'.
"""

from __future__ import annotations

import hashlib
import logging
import time
from typing import Protocol

import httpx
import psycopg

from nhl_ingest import reports
from nhl_ingest import repository as repo
from nhl_ingest.client import NhlSource
from nhl_ingest.pipeline import IngestResult

log = logging.getLogger("nhl.ingest.backfill")

STATS_REPORTS = [("skater", r) for r in reports.SKATER_REPORTS] + [
    ("goalie", r) for r in reports.GOALIE_REPORTS
]


def run_stats_backfill(
    conn: psycopg.Connection,
    source: NhlSource,
    seasons: list[int],
    game_type: int = 2,
) -> IngestResult:
    run_id = repo.start_run(
        conn, "nhl_stats_backfill", {"seasons": seasons, "game_type": game_type}
    )
    result = IngestResult(run_id=run_id, status="running")
    for season_id in seasons:
        for kind, report in STATS_REPORTS:
            label = f"{kind}/{report} {season_id}"
            try:
                rows = _load_report(conn, source, run_id, kind, report, season_id, game_type)
                conn.commit()
                result.stats[f"{kind}_{report}_rows"] += rows
                log.info("%s: %d rows", label, rows)
            except Exception as exc:  # noqa: BLE001 - keep going, report at the end
                conn.rollback()
                result.errors.append(f"{label}: {exc}")
                log.exception("%s failed", label)
    return _finish(conn, result)


def _load_report(
    conn: psycopg.Connection,
    source: NhlSource,
    run_id: int,
    kind: str,
    report: str,
    season_id: int,
    game_type: int,
) -> int:
    parse = reports.REPORT_PARSERS[(kind, report)]
    loaded, start = 0, 0
    while True:
        resp = source.get(reports.report_endpoint(kind, report, season_id, game_type, start))
        repo.archive_response(conn, run_id, resp)
        data = resp.data.get("data", [])
        loaded += repo.upsert_report_rows(conn, parse(resp.data, game_type))
        start += len(data)
        if not data or start >= int(resp.data.get("total", 0)):
            return loaded


# ------------------------------------------------------------------ MoneyPuck
class TextSource(Protocol):
    def get_text(self, path: str) -> str: ...


class MoneyPuckClient:
    """Downloads MoneyPuck season-summary CSVs (the files linked from moneypuck.com/data.htm)."""

    def __init__(
        self,
        base_url: str = "https://moneypuck.com",
        timeout: float = 60.0,
        min_interval: float = 2.0,
        http: httpx.Client | None = None,
    ):
        self._http = http or httpx.Client(
            base_url=base_url,
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "nhl-contract-analysis/0.1 (portfolio project)"},
        )
        self._min_interval = min_interval
        self._last = 0.0

    def _get(self, path: str) -> httpx.Response:
        wait = self._min_interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        resp = self._http.get(path)
        resp.raise_for_status()
        return resp

    def get_text(self, path: str) -> str:
        return self._get(path).text

    def get_bytes(self, url: str) -> bytes:
        """A file by absolute URL (the shot zips live on MoneyPuck's download host)."""
        return self._get(url).content

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> MoneyPuckClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def run_moneypuck_import(
    conn: psycopg.Connection,
    source: TextSource,
    start_years: list[int],
    playoffs: bool = False,
) -> IngestResult:
    game_type = 3 if playoffs else 2
    run_id = repo.start_run(
        conn, "moneypuck_import", {"start_years": start_years, "game_type": game_type}
    )
    result = IngestResult(run_id=run_id, status="running")
    parsers = {
        "skaters": reports.parse_moneypuck_skaters,
        "goalies": reports.parse_moneypuck_goalies,
    }
    for year in start_years:
        for kind, parse in parsers.items():
            path = reports.moneypuck_path(year, kind, playoffs)
            try:
                text = source.get_text(path)
                rows = repo.upsert_report_rows(conn, parse(text, game_type))
                conn.commit()
                result.stats[f"moneypuck_{kind}_rows"] += rows
                result.stats["files"] += 1
                sha = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
                log.info("%s: %d rows (sha %s)", path, rows, sha)
            except Exception as exc:  # noqa: BLE001
                conn.rollback()
                result.errors.append(f"{path}: {exc}")
                log.exception("%s failed", path)
    return _finish(conn, result)


def _finish(conn: psycopg.Connection, result: IngestResult) -> IngestResult:
    if not result.errors:
        result.status = "success"
    elif sum(result.stats.values()) > 0:
        result.status = "partial"
    else:
        result.status = "failed"
    repo.finish_run(
        conn,
        result.run_id,
        result.status,
        dict(result.stats),
        "\n".join(result.errors[:20]) or None,
    )
    return result
