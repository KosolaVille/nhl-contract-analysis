-- Goalies on the upcoming free agents list (Ville, 2026-12-22).
ALTER TABLE model.next_contract DROP CONSTRAINT next_contract_position_group_check;
ALTER TABLE model.next_contract
    ADD CONSTRAINT next_contract_position_group_check CHECK (position_group IN ('F', 'D', 'G'));

-- {games, signal, low, high}: how much a goalie's numbers stand on; NULL for skaters.
ALTER TABLE model.next_contract ADD COLUMN goalie_basis jsonb;

-- Goalies' likely contract is a fit on signed goalie deals, not the skaters' comparables.
-- Its leave-one-player-out errors, in share of the cap, next to two simpler guesses.
CREATE TABLE model.next_contract_goalie_test (
    season_id         integer PRIMARY KEY,
    n_deals           integer NOT NULL,
    mae_guess         numeric(8, 5) NOT NULL,
    mae_price         numeric(8, 5) NOT NULL,   -- price per goal
    mae_status        numeric(8, 5) NOT NULL,   -- the average RFA or UFA goalie deal
    mae_term          numeric(6, 3) NOT NULL,   -- years
    mae_term_status   numeric(6, 3) NOT NULL,
    passed            boolean NOT NULL,         -- closer than both simpler guesses
    built_at          timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT ON model.next_contract_goalie_test TO nhl_readonly;
