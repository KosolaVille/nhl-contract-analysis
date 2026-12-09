-- Valuation model: Goals Above Replacement per skater season, and backtest runs (phase 3).
-- Built by `nhl-model gar` and `nhl-model backtest`; see services/model/src/nhl_model/gar.py.
CREATE TABLE model.skater_gar (
    player_id       integer  NOT NULL,
    season_id       integer  NOT NULL,
    team            text,
    position_group  char(1)  CHECK (position_group IN ('F', 'D')),
    toi_sec         numeric(10, 1) NOT NULL,
    components      jsonb    NOT NULL,      -- {"ev_offense": 3.1, ...} in goals
    total           numeric(8, 3) NOT NULL, -- sum of components
    replacement     numeric(8, 3) NOT NULL, -- what a replacement player gives in the same time
    gar             numeric(8, 3) NOT NULL,
    built_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (player_id, season_id)
);

CREATE TABLE model.backtest_run (
    run_id      bigserial PRIMARY KEY,
    logic       text        NOT NULL,       -- candidate logic name
    baseline    text        NOT NULL,
    seasons     jsonb       NOT NULL,       -- {"20182019": {"baseline": 1.2, "candidate": 1.1}, ...}
    wins        smallint    NOT NULL,
    passed      boolean     NOT NULL,
    params      jsonb       NOT NULL DEFAULT '{}',
    run_at      timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT ON model.skater_gar, model.backtest_run TO nhl_readonly;
