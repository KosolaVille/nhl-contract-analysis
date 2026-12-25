-- Win probabilities of coming games (Ville 2026-12-25: "Kokoonpano ja sopimukset").
-- Built by `nhl-model game-forecast`. A game's row is replaced until the game starts and
-- then left alone, so the last forecast before the game can be compared with the result.
CREATE TABLE model.game_forecast (
    game_id     bigint       PRIMARY KEY,
    season_id   integer      NOT NULL,
    built_at    timestamptz  NOT NULL DEFAULT now(),
    home_win    numeric(5, 4) NOT NULL CHECK (home_win > 0 AND home_win < 1),
    -- What the page needs to redo the sum when a visitor changes a lineup; see
    -- services/model/src/nhl_model/game_forecast.py.
    detail      jsonb        NOT NULL
);
CREATE INDEX game_forecast_season_idx ON model.game_forecast (season_id);

GRANT SELECT ON model.game_forecast TO nhl_readonly;
