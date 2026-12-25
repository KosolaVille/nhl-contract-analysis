-- "How accurate is the model?" page (Ville, 2026-12-25). Both tables hold the newest
-- `nhl-model value` run of a season and are replaced by the next one.

-- The walk-forward test behind next_contract_test.walk_forward, deal by deal: what the
-- likely contract would have been from deals signed in earlier months only. Dollars a year.
CREATE TABLE model.deal_test (
    season_id        integer NOT NULL,          -- season valued by the run
    contract_id      bigint  NOT NULL REFERENCES contracts.contract (contract_id) ON DELETE CASCADE,
    player_id        integer NOT NULL,
    signed           date    NOT NULL,
    position_group   text    NOT NULL CHECK (position_group IN ('F', 'D')),
    fa_status        text    NOT NULL CHECK (fa_status IN ('RFA', 'UFA')),
    term             smallint NOT NULL,
    paid             numeric(14, 0) NOT NULL,   -- cap hit + the share of bonuses counted as pay
    predicted        numeric(14, 0) NOT NULL,
    predicted_term   smallint NOT NULL,
    predicted_known_term numeric(14, 0) NOT NULL,  -- given the length he really signed for
    simple_guess     numeric(14, 0) NOT NULL,   -- average of the ten most similar earlier deals
    PRIMARY KEY (season_id, contract_id)
);

-- calibration.py: how often a player's season landed inside the range the model would have
-- shown before it, in dollars. Per past season; the range is fitted on earlier seasons.
CREATE TABLE model.range_test (
    season_id     integer NOT NULL,             -- season valued by the run
    player_type   text    NOT NULL CHECK (player_type IN ('skater', 'goalie')),
    tested_season integer NOT NULL,
    n             integer NOT NULL,
    within50      numeric(6, 4) NOT NULL,
    within90      numeric(6, 4) NOT NULL,
    below90       numeric(6, 4) NOT NULL,       -- under the 90 % range; the rest missed above it
    PRIMARY KEY (season_id, player_type, tested_season)
);

-- Position groups whose likely contract the site showed after the run: a hidden number is not a
-- published forecast. NULL: runs before this column (2026-12-25), when all three were shown.
ALTER TABLE model.forecast_run ADD COLUMN likely_shown text[];

GRANT SELECT ON model.deal_test, model.range_test TO nhl_readonly;
