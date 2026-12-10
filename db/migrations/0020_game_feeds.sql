-- Game-level feeds for RAPM (Ville 2026-12-10): who was on the ice (NHL shift charts),
-- what happened (NHL play-by-play) and the xG of each shot (MoneyPuck shot data).
-- Loaded by `nhl-ingest games` and `nhl-ingest moneypuck-shots` on Ville's machine.
-- Raw payloads are not archived here: at ~2 per game they would dwarf the database.

-- One row per game and feed load: lets a rerun skip games already loaded.
CREATE TABLE core.nhl_game_feed (
    game_id      integer  PRIMARY KEY,           -- e.g. 2024020001
    season_id    integer  NOT NULL,
    game_type    smallint NOT NULL,
    home_team_id integer,
    away_team_id integer,
    status       text     NOT NULL CHECK (status IN ('ok', 'no_shifts', 'no_plays', 'failed')),
    -- no_shifts also covers incomplete shift charts (see note); retried only with --retry
    shift_rows   integer  NOT NULL DEFAULT 0,
    event_rows   integer  NOT NULL DEFAULT 0,
    note         text,
    updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX nhl_game_feed_season_idx ON core.nhl_game_feed (season_id, game_type, status);

-- Shift charts (api.nhle.com/stats/rest/en/shiftcharts), shifts only (typeCode 517).
-- Times are seconds from the start of the game: (period - 1) * 1200 + time in period.
CREATE TABLE core.nhl_shift (
    game_id    integer  NOT NULL,
    player_id  integer  NOT NULL,
    team_id    integer  NOT NULL,
    period     smallint NOT NULL,
    start_sec  integer  NOT NULL,
    end_sec    integer  NOT NULL CHECK (end_sec > start_sec),
    PRIMARY KEY (game_id, player_id, period, start_sec)
);

-- Play-by-play events (api-web.nhle.com/v1/gamecenter/{id}/play-by-play), shootout left out.
-- zone_code is from the event owner's view (O = its offensive zone), as the NHL gives it.
CREATE TABLE core.nhl_pbp_event (
    game_id         integer  NOT NULL,
    event_id        integer  NOT NULL,
    sort_order      integer,
    period          smallint NOT NULL,
    game_sec        integer  NOT NULL,
    type_key        text     NOT NULL,            -- faceoff, goal, shot-on-goal, penalty, ...
    owner_team_id   integer,
    zone_code       char(1),
    situation_code  text,                         -- away goalie, away skaters, home skaters, home goalie
    home_score      smallint,                     -- after the event, on goals
    away_score      smallint,
    PRIMARY KEY (game_id, event_id)
);
CREATE INDEX nhl_pbp_event_type_idx ON core.nhl_pbp_event (game_id, type_key);

-- MoneyPuck shot data (peter-tanner.com/moneypuck/downloads/shots_YYYY.zip, linked from
-- moneypuck.com/data.htm). Free for non-commercial use; credit MoneyPuck.
CREATE TABLE core.moneypuck_shot (
    season_id       integer  NOT NULL,
    game_id         integer  NOT NULL,            -- full NHL id: start year * 1e6 + MoneyPuck game_id
    shot_id         integer  NOT NULL,
    game_type       smallint NOT NULL,
    period          smallint NOT NULL,
    game_sec        integer  NOT NULL,            -- MoneyPuck "time": seconds from the start of the game
    event           text     NOT NULL,            -- SHOT, MISS, GOAL
    team_code       text     NOT NULL,
    is_home         boolean  NOT NULL,
    home_skaters    smallint,
    away_skaters    smallint,
    x_goal          numeric(7, 5) NOT NULL,
    shooter_id      integer,
    empty_net       boolean  NOT NULL DEFAULT false,
    home_goals      smallint,                     -- score before the shot
    away_goals      smallint,
    PRIMARY KEY (game_id, shot_id)
);
CREATE INDEX moneypuck_shot_season_idx ON core.moneypuck_shot (season_id, game_type);

-- MoneyPuck lines/pairings season summary (lines.csv). Not used by the model yet (Q8).
CREATE TABLE core.moneypuck_line (
    season_id     integer  NOT NULL,
    game_type     smallint NOT NULL,
    team          text     NOT NULL,
    line_id       text     NOT NULL,
    situation     text     NOT NULL,
    position      text,                           -- line, pairing
    name          text,
    games_played  smallint,
    icetime_sec   numeric(10, 1),
    xgoals_pct    numeric(6, 4),
    data          jsonb    NOT NULL,
    updated_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (season_id, game_type, team, line_id, situation)
);

GRANT SELECT ON core.nhl_game_feed, core.nhl_shift, core.nhl_pbp_event,
                core.moneypuck_shot, core.moneypuck_line TO nhl_readonly;
