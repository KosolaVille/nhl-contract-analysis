-- 5v5 RAPM per player and season (`nhl-model rapm`, Ville 2026-12-10). xG per 60 effects
-- on the team's rates while he is on the ice: xgf60 + = more for, xga60 + = more against.
CREATE TABLE model.skater_rapm (
    player_id  integer       NOT NULL,
    season_id  integer       NOT NULL,
    toi_sec    integer       NOT NULL,   -- 5v5 time in the regression's stints
    xgf60      numeric(8, 4) NOT NULL,
    xga60      numeric(8, 4) NOT NULL,
    built_at   timestamptz   NOT NULL DEFAULT now(),
    PRIMARY KEY (player_id, season_id)
);

-- One row per season fit: lambda, covariates and data checks.
CREATE TABLE model.rapm_build (
    season_id   integer     PRIMARY KEY,
    lambda      numeric     NOT NULL,
    games       integer     NOT NULL,
    diagnostics jsonb       NOT NULL,   -- stints, shots, match rates, cv errors, covariates
    built_at    timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT ON model.skater_rapm, model.rapm_build TO nhl_readonly;
