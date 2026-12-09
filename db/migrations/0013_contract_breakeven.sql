-- Q27/Q28 (Ville, 2026-12-09): what a player must produce for his contract to be fair.
CREATE TABLE model.contract_breakeven (
    contract_id     bigint  NOT NULL REFERENCES contracts.contract (contract_id) ON DELETE CASCADE,
    season_id       integer NOT NULL,          -- season the valuation was made for
    year_season     integer NOT NULL,          -- each remaining season of the contract
    cap             numeric(12, 0) NOT NULL,   -- official, then +5 % a year
    breakeven_gar   numeric(8, 2) NOT NULL,
    expected_gar    numeric(8, 2) NOT NULL,    -- projection moved along the aging curve
    required        jsonb NOT NULL,            -- goals, assists, points, toi_per_game_min
    expected        jsonb NOT NULL,
    PRIMARY KEY (contract_id, season_id, year_season)
);

ALTER TABLE model.contract_value
    ADD COLUMN payback_season integer,         -- first season expected >= break-even
    ADD COLUMN success_pct    numeric(5, 1),   -- share of comparable players who made it
    ADD COLUMN n_comparables  integer;

GRANT SELECT ON model.contract_breakeven TO nhl_readonly;
