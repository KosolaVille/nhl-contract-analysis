-- Paper bets (Ville 2026-12-26: "emme lyö oikeasti vetoa, seuraamme vain olisiko malli
-- voitollinen"). No real bets are placed. docs/paper-bets.md has the rules.

-- One row per call to The Odds API, written before the call: the free plan has 500 credits a
-- month, and a call that failed may have cost some.
CREATE TABLE core.odds_fetch (
    fetched_at    timestamptz PRIMARY KEY,
    ok            boolean     NOT NULL DEFAULT false,         -- the answer was saved
    games         smallint    NOT NULL DEFAULT 0,             -- matched to ours
    credits_left  integer                        -- as the API reports it
);

CREATE TABLE core.game_odds (
    game_id     bigint        NOT NULL REFERENCES core.game (game_id) ON DELETE CASCADE,
    fetched_at  timestamptz   NOT NULL REFERENCES core.odds_fetch (fetched_at) ON DELETE CASCADE,
    book        text          NOT NULL,
    market      text          NOT NULL CHECK (market IN ('winner', 'puck_line', 'total')),
    -- winner: 0. puck_line: the home team's handicap. total: the goal line.
    point       numeric(4, 2) NOT NULL,
    price_a     numeric(8, 3) NOT NULL CHECK (price_a > 1),   -- decimal; home or over
    price_b     numeric(8, 3) NOT NULL CHECK (price_b > 1),   -- away or under
    PRIMARY KEY (game_id, fetched_at, book, market, point)
);

-- Every market the model looked at, bet or not, so that the model and the market can be
-- compared on all games. Written once before the game; only the last columns change later.
CREATE TABLE model.paper_bet (
    game_id       bigint        NOT NULL REFERENCES core.game (game_id) ON DELETE CASCADE,
    market        text          NOT NULL CHECK (market IN ('winner', 'puck_line', 'total')),
    season_id     integer       NOT NULL,
    decided_at    timestamptz   NOT NULL DEFAULT now(),
    odds_at       timestamptz   NOT NULL,
    start_at      timestamptz   NOT NULL,        -- as known when decided
    point         numeric(4, 2) NOT NULL,
    books         smallint      NOT NULL,
    -- Chance of home / over when the bet is not returned (push).
    p_model       numeric(5, 4) NOT NULL CHECK (p_model > 0 AND p_model < 1),
    p_market      numeric(5, 4) NOT NULL CHECK (p_market > 0 AND p_market < 1),
    p_push        numeric(5, 4) NOT NULL DEFAULT 0,
    price_a       numeric(8, 3) NOT NULL,        -- the middle price of the books
    price_b       numeric(8, 3) NOT NULL,
    best_a        numeric(8, 3) NOT NULL,        -- the highest price at that moment
    best_b        numeric(8, 3) NOT NULL,
    bet           text          CHECK (bet IN ('a', 'b')),    -- NULL = no bet
    edge          numeric(6, 4) NOT NULL,        -- expected return of the better side
    -- After the game.
    p_close       numeric(5, 4),                 -- the market's chance just before the start, same point
    outcome       text          CHECK (outcome IN ('a', 'b', 'push', 'void')),
    profit        numeric(8, 3),                 -- units, at the middle price; NULL without a bet
    profit_best   numeric(8, 3),
    settled_at    timestamptz,
    PRIMARY KEY (game_id, market)
);
CREATE INDEX paper_bet_season_idx ON model.paper_bet (season_id);

GRANT SELECT ON core.odds_fetch, core.game_odds, model.paper_bet TO nhl_readonly;
