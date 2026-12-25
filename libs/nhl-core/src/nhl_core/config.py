from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_migrations_dir() -> Path:
    # libs/nhl-core/src/nhl_core/config.py -> repo root /db/migrations
    return Path(__file__).resolve().parents[4] / "db" / "migrations"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Owner connection: migrations and ingest (writes).
    database_url: str = "postgresql://nhl_owner:change-me-owner@localhost:5432/nhl"
    # Read-only connection: API and agent. Falls back to database_url if unset.
    readonly_database_url: str | None = None

    readonly_db_user: str = "nhl_app_reader"
    readonly_db_password: str | None = None

    migrations_dir: Path = _default_migrations_dir()

    nhl_api_base_url: str = "https://api-web.nhle.com/v1"
    nhl_api_timeout_seconds: float = 20.0
    nhl_api_min_interval_seconds: float = 0.3
    nhl_api_max_retries: int = 5
    ingest_teams: str = ""
    # NHL stats REST (season reports, all players since 2015-16) and MoneyPuck CSVs.
    nhl_stats_base_url: str = "https://api.nhle.com"
    moneypuck_base_url: str = "https://moneypuck.com"
    moneypuck_min_interval_seconds: float = 2.0
    # The Odds API (paper bets). Without a key no odds are fetched.
    odds_api_base_url: str = "https://api.the-odds-api.com"
    odds_api_key: str = ""

    @property
    def reader_url(self) -> str:
        return self.readonly_database_url or self.database_url

    @property
    def ingest_team_list(self) -> list[str]:
        return [t.strip().upper() for t in self.ingest_teams.split(",") if t.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
