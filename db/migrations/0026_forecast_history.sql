-- Forecast history (Ville, 2026-12-25): every `nhl-model value` run replaces the values and
-- next-contract predictions the site shows. Here each run is also kept, so the forecasts
-- can later be compared with what happened. Rows are only ever added.
CREATE TABLE model.forecast_run (
    run_id           bigserial   PRIMARY KEY,
    season_id        integer     NOT NULL,          -- season valued
    run_at           timestamptz NOT NULL DEFAULT now(),
    git_sha          text,                          -- model version
    params           jsonb       NOT NULL DEFAULT '{}',  -- value options used, as in eval_run
    season_progress  numeric(5, 4),                 -- share of the league's games played
    cap              numeric(12, 0),                -- the season's upper limit
    -- The market in use per position, in shares of the cap:
    -- {"F": {"price_pct": 0.0116, "rfa_discount_pct": -0.004, "base_pct": 0}}
    market           jsonb       NOT NULL DEFAULT '{}'
);
CREATE INDEX forecast_run_season_idx ON model.forecast_run (season_id, run_at);

-- One row per contract and view. contract_id has no foreign key: the history must outlive
-- a contract record that is removed or replaced.
CREATE TABLE model.forecast_value (
    run_id        bigint  NOT NULL REFERENCES model.forecast_run (run_id) ON DELETE CASCADE,
    contract_id   bigint  NOT NULL,
    view          text    NOT NULL
        CHECK (view IN ('projection', 'season', 'contract', 'to_date')),
    player_id     integer NOT NULL,
    cap_hit       numeric(14, 0) NOT NULL,
    gar           numeric(8, 3)  NOT NULL,   -- projection: season so far + rest of the season
    gar_low       numeric(8, 3)  NOT NULL,   -- 90 % range
    gar_high      numeric(8, 3)  NOT NULL,
    value         numeric(14, 0) NOT NULL,
    value_low     numeric(14, 0) NOT NULL,
    value_high    numeric(14, 0) NOT NULL,
    value_low50   numeric(14, 0),            -- projection only: 50 % range
    value_high50  numeric(14, 0),
    surplus       numeric(14, 0) NOT NULL,
    category      text    NOT NULL,
    seasons       numeric(5, 2),             -- views only: seasons the per-season figures cover
    components    jsonb,                     -- projection only: goals per component
    realized_gar  numeric(8, 3),             -- projection only: the season so far
    gar_full      numeric(8, 3),             -- projection only: a full season at this level
    future_gar    jsonb,                     -- projection only: {"20272028": 5.2}, skaters' later years
    PRIMARY KEY (run_id, contract_id, view)
);
CREATE INDEX forecast_value_player_idx ON model.forecast_value (player_id, view);

CREATE TABLE model.forecast_next_contract (
    run_id          bigint  NOT NULL REFERENCES model.forecast_run (run_id) ON DELETE CASCADE,
    player_id       integer NOT NULL,
    contract_id     bigint  NOT NULL,        -- the expiring deal
    position_group  text    NOT NULL,
    fa_status       text    NOT NULL,
    deserved_aav    numeric(14, 0) NOT NULL,
    deserved_term   integer NOT NULL,
    deserved_by_term jsonb  NOT NULL,        -- [{term, aav}]: he may sign for another term
    deserved_years  jsonb   NOT NULL,        -- [{season_id, cap, gar, value}]
    likely_aav      numeric(14, 0),
    likely_term     integer,
    likely_cap_pct  numeric(7, 5),
    goalie_basis    jsonb,                   -- {games, signal, low, high}; NULL for skaters
    extended        boolean NOT NULL,        -- the new deal was already known: not a forecast
    PRIMARY KEY (run_id, player_id)
);
CREATE INDEX forecast_next_contract_player_idx ON model.forecast_next_contract (player_id);

GRANT SELECT ON model.forecast_run, model.forecast_value, model.forecast_next_contract
    TO nhl_readonly;
