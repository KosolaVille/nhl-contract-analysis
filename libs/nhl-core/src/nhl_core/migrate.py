"""Minimal, dependency-free SQL migration runner.

Applies db/migrations/NNNN_*.sql in order, once each, inside a transaction per file,
and records them in ops.schema_migration. Also creates the read-only login role
from environment variables so no password lives in SQL files.
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import sys
from pathlib import Path

import psycopg
from psycopg import sql

from nhl_core.config import get_settings
from nhl_core.db import connect

log = logging.getLogger("nhl.migrate")

LOCK_ID = 727_001  # arbitrary advisory lock key


def checksum(data: bytes) -> str:
    """Checksum of a migration file, the same for LF and CRLF line endings.

    A Windows checkout (core.autocrlf) turns LF into CRLF, so a database migrated there
    and moved to a Linux server would otherwise look as if every file had changed.
    """
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def accepted_checksums(data: bytes) -> set[str]:
    """Recorded checksums that mean "unchanged": the current one, and the raw LF and CRLF
    hashes that earlier versions of this runner stored."""
    lf = data.replace(b"\r\n", b"\n")
    crlf = lf.replace(b"\n", b"\r\n")
    return {checksum(data), hashlib.sha256(lf).hexdigest(), hashlib.sha256(crlf).hexdigest()}


def _ensure_bookkeeping(conn: psycopg.Connection) -> None:
    conn.execute("CREATE SCHEMA IF NOT EXISTS ops")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ops.schema_migration (
            version     text PRIMARY KEY,
            checksum    text NOT NULL,
            applied_at  timestamptz NOT NULL DEFAULT now()
        )
        """
    )


def pending_migrations(conn: psycopg.Connection, migrations_dir: Path) -> list[Path]:
    applied = {
        r["version"]: r["checksum"]
        for r in conn.execute("SELECT version, checksum FROM ops.schema_migration").fetchall()
    }
    files = sorted(migrations_dir.glob("[0-9][0-9][0-9][0-9]_*.sql"))
    todo = []
    for f in files:
        if f.stem in applied:
            if applied[f.stem] not in accepted_checksums(f.read_bytes()):
                raise RuntimeError(
                    f"Migration {f.name} was changed after it was applied. "
                    "Add a new migration instead of editing an old one."
                )
            continue
        todo.append(f)
    return todo


def ensure_readonly_login(conn: psycopg.Connection, user: str, password: str) -> None:
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (user,)).fetchone()
    verb = sql.SQL("ALTER") if exists else sql.SQL("CREATE")
    conn.execute(
        sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(
            verb, sql.Identifier(user), sql.Literal(password)
        )
    )
    conn.execute(sql.SQL("GRANT nhl_readonly TO {}").format(sql.Identifier(user)))
    # Guard rails for ad-hoc agent queries.
    conn.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '5s'").format(sql.Identifier(user)))
    conn.execute(
        sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(sql.Identifier(user))
    )


def migrate(database_url: str, migrations_dir: Path) -> list[str]:
    applied: list[str] = []
    with connect(database_url, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
        try:
            _ensure_bookkeeping(conn)
            for f in pending_migrations(conn, migrations_dir):
                log.info("applying %s", f.name)
                with conn.transaction():
                    conn.execute(f.read_text(encoding="utf-8"))
                    conn.execute(
                        "INSERT INTO ops.schema_migration (version, checksum) VALUES (%s, %s)",
                        (f.stem, checksum(f.read_bytes())),
                    )
                applied.append(f.stem)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))
    return applied


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(description="Apply database migrations.")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--migrations-dir", type=Path, default=None)
    args = parser.parse_args(argv)

    settings = get_settings()
    url = args.database_url or settings.database_url
    applied = migrate(url, args.migrations_dir or settings.migrations_dir)
    log.info("applied %d migration(s): %s", len(applied), ", ".join(applied) or "-")

    if settings.readonly_db_password:
        with connect(url, autocommit=True) as conn:
            ensure_readonly_login(conn, settings.readonly_db_user, settings.readonly_db_password)
        log.info("read-only login %s is ready", settings.readonly_db_user)
    return 0


if __name__ == "__main__":
    sys.exit(main())
