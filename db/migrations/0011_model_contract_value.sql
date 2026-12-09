-- Valuation model step 3: price per goal and each contract's value (built by `nhl-model value`).
CREATE TABLE model.market_fit (
    season_id         integer PRIMARY KEY,     -- season valued
    price_pct         numeric(10, 6) NOT NULL, -- share of the cap per goal above replacement (UFA)
    rfa_discount_pct  numeric(10, 6) NOT NULL, -- share of the cap an RFA deal saves
    n_contracts       integer NOT NULL,
    sigma_per60       numeric(8, 4) NOT NULL,  -- projection RMSE, GAR per 60 (backtest)
    built_at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE model.contract_value (
    contract_id     bigint  NOT NULL REFERENCES contracts.contract (contract_id) ON DELETE CASCADE,
    season_id       integer NOT NULL,
    player_id       integer NOT NULL,
    cap_hit         numeric(12, 0) NOT NULL,
    projected_gar   numeric(8, 3) NOT NULL,
    gar_low         numeric(8, 3) NOT NULL,
    gar_high        numeric(8, 3) NOT NULL,
    value           numeric(12, 0) NOT NULL,
    value_low       numeric(12, 0) NOT NULL,
    value_high      numeric(12, 0) NOT NULL,
    surplus         numeric(12, 0) NOT NULL,
    category        text NOT NULL CHECK (category IN ('Bargain', 'Fair', 'Overpay', 'Dead money')),
    rfa_saving      numeric(12, 0),
    factors         jsonb NOT NULL,            -- [["ev_offense", 4.1], ...] goals
    components      jsonb NOT NULL,            -- projected goals per component
    built_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (contract_id, season_id)
);
CREATE INDEX contract_value_season_idx ON model.contract_value (season_id, surplus);

GRANT SELECT ON model.market_fit, model.contract_value TO nhl_readonly;
