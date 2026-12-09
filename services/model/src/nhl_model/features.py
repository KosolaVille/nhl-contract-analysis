"""Player features for the valuation model (pure functions, no I/O).

For a target season, each feature blends the three previous regular seasons with
weights 0.5 / 0.3 / 0.2 (most recent first). A season's weight is also scaled by how much
of it the player played, so a 10-game season counts less than an 82-game one. Missing
seasons drop out and the remaining weights are renormalised.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

SEASON_WEIGHTS = (0.5, 0.3, 0.2)
FULL_SEASON_GAMES = 82
# Age is measured on this day of the target season's first year (the CBA's cut-off for
# age-based rules is similar; exact choice matters little for a regression feature).
AGE_REFERENCE = (9, 15)

RATE_FEATURES = (
    "ev_points_per_60",
    "pp_points_per_60",
    "ev_toi_per_game_sec",
    "pp_toi_per_game_sec",
    "sh_toi_per_game_sec",
    "corsi_pct_5v5",
    "fenwick_pct_5v5",
    "xgoals_pct_5v5",
)


@dataclass(frozen=True)
class SeasonRow:
    season_id: int
    games_played: int
    values: dict[str, float | None]


@dataclass(frozen=True)
class FeatureRow:
    player_id: int
    season_id: int
    position_group: str | None  # F or D
    age: float | None
    seasons_used: int
    games_prior: int
    features: dict[str, float | None]


def previous_seasons(season_id: int, n: int = 3) -> list[int]:
    start = season_id // 10000
    return [(start - k) * 10000 + (start - k + 1) for k in range(1, n + 1)]


def age_on(birth_date: date | None, season_id: int) -> float | None:
    if birth_date is None:
        return None
    month, day = AGE_REFERENCE
    ref = date(season_id // 10000, month, day)
    return round((ref - birth_date).days / 365.25, 2)


def position_group(position: str | None) -> str | None:
    if position is None:
        return None
    return "D" if position == "D" else ("F" if position in {"C", "L", "R"} else None)


def weighted_features(rows: list[SeasonRow], season_id: int) -> tuple[dict, int, int]:
    """Blend the prior seasons. Returns (features, seasons_used, games_prior)."""
    by_season = {r.season_id: r for r in rows}
    used = []
    for weight, sid in zip(SEASON_WEIGHTS, previous_seasons(season_id), strict=True):
        row = by_season.get(sid)
        if row and row.games_played > 0:
            share = min(row.games_played, FULL_SEASON_GAMES) / FULL_SEASON_GAMES
            used.append((weight * share, row))
    features: dict[str, float | None] = {}
    for name in RATE_FEATURES:
        pairs = [(w, r.values.get(name)) for w, r in used if r.values.get(name) is not None]
        total = sum(w for w, _ in pairs)
        features[name] = round(sum(w * float(v) for w, v in pairs) / total, 4) if total else None
    return features, len(used), sum(r.games_played for _, r in used)


def build_features(
    player_id: int,
    season_id: int,
    rows: list[SeasonRow],
    birth_date: date | None,
    position: str | None,
) -> FeatureRow:
    feats, used, games = weighted_features(rows, season_id)
    return FeatureRow(
        player_id=player_id,
        season_id=season_id,
        position_group=position_group(position),
        age=age_on(birth_date, season_id),
        seasons_used=used,
        games_prior=games,
        features=feats,
    )
