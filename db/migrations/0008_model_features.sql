-- Valuation model: per-player feature rows for a target season (phase 3).
-- Built by `nhl-model features`; each row blends the three seasons before season_id.
CREATE SCHEMA IF NOT EXISTS model;

CREATE TABLE model.skater_features (
    player_id       integer  NOT NULL,
    season_id       integer  NOT NULL,      -- target season (features use the 3 before it)
    position_group  char(1)  CHECK (position_group IN ('F', 'D')),
    age             numeric(5, 2),          -- on 15 September of the target season
    seasons_used    smallint NOT NULL,
    games_prior     smallint NOT NULL,
    features        jsonb    NOT NULL,      -- {"ev_points_per_60": 2.1, ...}
    built_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (player_id, season_id)
);

GRANT USAGE ON SCHEMA model TO nhl_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA model TO nhl_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA model GRANT SELECT ON TABLES TO nhl_readonly;
