-- Goalie valuation (Ville 2026-12-09 round 3, built 2026-12-11): GSAx by shot danger,
-- strongly shrunk. Goalie values go into model.contract_value and contract_value_view like
-- skaters', but only when this backtest passes (closer than the league rate in at least
-- 5 of the 8 seasons tested).
CREATE TABLE model.goalie_test (
    season_id         integer PRIMARY KEY,           -- valuation season the test was run for
    k_mult            numeric(6, 2) NOT NULL,        -- prior strength kept (x method of moments)
    n_goalie_seasons  integer NOT NULL,
    seasons_better    integer NOT NULL,
    seasons_tested    integer NOT NULL,
    passed            boolean NOT NULL,
    sigma             numeric(8, 4) NOT NULL,        -- sd of GSAx per sqrt(xG faced)
    details           jsonb   NOT NULL DEFAULT '{}', -- per season errors, grid, price, k
    built_at          timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT ON model.goalie_test TO nhl_readonly;
