-- Bookmaker odds, collected for the coming betting model (docs/data-sources.md). No bets.
-- Raw odds must not get an API endpoint or a page of their own: the source forbids passing
-- the data on.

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
    market      text          NOT NULL CHECK (market IN ('winner', 'total')),
    point       numeric(4, 2) NOT NULL,          -- winner: 0. total: the goal line.
    price_a     numeric(8, 3) NOT NULL CHECK (price_a > 1),   -- decimal; home or over
    price_b     numeric(8, 3) NOT NULL CHECK (price_b > 1),   -- away or under
    PRIMARY KEY (game_id, fetched_at, book, market, point)
);

-- Player odds are asked game by game, so each game has its own row, written before the call.
CREATE TABLE core.player_odds_fetch (
    game_id       bigint      PRIMARY KEY REFERENCES core.game (game_id) ON DELETE CASCADE,
    tries         smallint    NOT NULL DEFAULT 1,
    fetched_at    timestamptz NOT NULL,          -- of the latest try
    answered      boolean     NOT NULL DEFAULT false,         -- odds came: not asked again
    credits_left  integer
);

CREATE TABLE core.player_odds (
    game_id      bigint        NOT NULL REFERENCES core.player_odds_fetch (game_id) ON DELETE CASCADE,
    book         text          NOT NULL,
    market       text          NOT NULL CHECK (market IN ('shots')),
    player_name  text          NOT NULL,         -- as the bookmaker writes it
    point        numeric(4, 2) NOT NULL,
    price_over   numeric(8, 3) CHECK (price_over > 1),        -- some books offer only one side
    price_under  numeric(8, 3) CHECK (price_under > 1),
    PRIMARY KEY (game_id, book, market, player_name, point),
    CHECK (price_over IS NOT NULL OR price_under IS NOT NULL)
);

GRANT SELECT ON core.odds_fetch, core.game_odds, core.player_odds_fetch, core.player_odds
    TO nhl_readonly;
