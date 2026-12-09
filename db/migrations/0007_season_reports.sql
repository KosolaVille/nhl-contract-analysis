-- Season-level reports for the valuation model (phase 1).
--
-- 1. NHL stats REST (api.nhle.com/stats/rest): one row per player, season and game type,
--    aggregated over all teams the player played for. Covers every NHL player since 2015-16,
--    including players who are no longer on a roster, so there is no FK to core.player.
--    Three skater reports (summary, timeonice, summaryshooting) fill different columns of
--    the same row.
-- 2. MoneyPuck season summaries (moneypuck.com/data.htm): one row per player, season and
--    situation (all, 5on5, 5on4, 4on5, other). A handful of columns are typed for the model;
--    the full CSV row is kept in `data` so later features need no re-import.
--    MoneyPuck data is free for non-commercial use and must be credited.

CREATE TABLE core.nhl_skater_season (
    player_id            integer  NOT NULL,
    season_id            integer  NOT NULL,
    game_type            smallint NOT NULL,   -- 2 = regular season, 3 = playoffs
    full_name            text,
    position             text,
    shoots               text,
    team_abbrevs         text,                -- 'TOR' or 'TOR,BOS' after a trade
    games_played         smallint,
    -- summary
    goals                smallint,
    assists              smallint,
    points               smallint,
    plus_minus           smallint,
    pim                  smallint,
    shots                smallint,
    shooting_pct         numeric(6, 4),
    ev_goals             smallint,
    ev_points            smallint,
    pp_goals             smallint,
    pp_points            smallint,
    sh_goals             smallint,
    sh_points            smallint,
    gw_goals             smallint,
    ot_goals             smallint,
    faceoff_win_pct      numeric(6, 4),
    -- timeonice (season totals, seconds)
    toi_sec              integer,
    ev_toi_sec           integer,
    pp_toi_sec           integer,
    sh_toi_sec           integer,
    shifts               integer,
    -- summaryshooting (all situations Corsi = SAT, Fenwick = USAT; relative values are fractions)
    sat_for              integer,
    sat_against          integer,
    sat_relative         numeric(6, 4),
    usat_for             integer,
    usat_against         integer,
    usat_relative        numeric(6, 4),
    toi_5v5_per_game_sec numeric(8, 2),
    updated_at           timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (player_id, season_id, game_type)
);
CREATE INDEX nhl_skater_season_season_idx ON core.nhl_skater_season (season_id, game_type);

CREATE TABLE core.nhl_goalie_season (
    player_id          integer  NOT NULL,
    season_id          integer  NOT NULL,
    game_type          smallint NOT NULL,
    full_name          text,
    catches            text,
    team_abbrevs       text,
    games_played       smallint,
    games_started      smallint,
    wins               smallint,
    losses             smallint,
    ot_losses          smallint,
    shutouts           smallint,
    shots_against      integer,
    saves              integer,
    goals_against      integer,
    save_pct           numeric(6, 4),
    goals_against_avg  numeric(6, 3),
    toi_sec            integer,
    updated_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (player_id, season_id, game_type)
);
CREATE INDEX nhl_goalie_season_season_idx ON core.nhl_goalie_season (season_id, game_type);

CREATE TABLE core.moneypuck_skater_season (
    player_id               integer  NOT NULL,
    season_id               integer  NOT NULL,
    game_type               smallint NOT NULL,
    situation               text     NOT NULL,   -- all, 5on5, 5on4, 4on5, other
    name                    text,
    team                    text,
    position                text,
    games_played            smallint,
    icetime_sec             numeric(10, 1),
    shifts                  integer,
    game_score              numeric(8, 3),
    on_ice_xgoals_pct       numeric(6, 4),
    off_ice_xgoals_pct      numeric(6, 4),
    on_ice_corsi_pct        numeric(6, 4),
    off_ice_corsi_pct       numeric(6, 4),
    on_ice_fenwick_pct      numeric(6, 4),
    off_ice_fenwick_pct     numeric(6, 4),
    i_xgoals                numeric(8, 3),
    i_goals                 smallint,
    i_points                smallint,
    i_primary_assists       smallint,
    i_secondary_assists     smallint,
    i_shots_on_goal         smallint,
    on_ice_xgoals_for       numeric(8, 3),
    on_ice_xgoals_against   numeric(8, 3),
    on_ice_goals_for        smallint,
    on_ice_goals_against    smallint,
    data                    jsonb    NOT NULL,   -- the full CSV row
    updated_at              timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (player_id, season_id, game_type, situation)
);
CREATE INDEX moneypuck_skater_season_season_idx
    ON core.moneypuck_skater_season (season_id, game_type, situation);

CREATE TABLE core.moneypuck_goalie_season (
    player_id            integer  NOT NULL,
    season_id            integer  NOT NULL,
    game_type            smallint NOT NULL,
    situation            text     NOT NULL,
    name                 text,
    team                 text,
    games_played         smallint,
    icetime_sec          numeric(10, 1),
    xgoals               numeric(8, 3),
    goals                smallint,
    unblocked_attempts   integer,
    shots_on_goal        integer,
    low_danger_shots     integer,
    medium_danger_shots  integer,
    high_danger_shots    integer,
    low_danger_xgoals    numeric(8, 3),
    medium_danger_xgoals numeric(8, 3),
    high_danger_xgoals   numeric(8, 3),
    low_danger_goals     smallint,
    medium_danger_goals  smallint,
    high_danger_goals    smallint,
    data                 jsonb    NOT NULL,
    updated_at           timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (player_id, season_id, game_type, situation)
);

-- Per-60 rates by strength from the NHL report; the model's starting features.
CREATE VIEW core.v_skater_season_rates AS
SELECT
    s.player_id,
    s.season_id,
    s.full_name,
    s.position,
    s.team_abbrevs,
    s.games_played,
    s.ev_toi_sec,
    s.pp_toi_sec,
    s.sh_toi_sec,
    round(s.ev_points * 3600.0 / NULLIF(s.ev_toi_sec, 0), 3) AS ev_points_per_60,
    round(s.pp_points * 3600.0 / NULLIF(s.pp_toi_sec, 0), 3) AS pp_points_per_60,
    round(s.ev_toi_sec::numeric / NULLIF(s.games_played, 0), 1) AS ev_toi_per_game_sec,
    round(s.pp_toi_sec::numeric / NULLIF(s.games_played, 0), 1) AS pp_toi_per_game_sec,
    round(s.sh_toi_sec::numeric / NULLIF(s.games_played, 0), 1) AS sh_toi_per_game_sec,
    m.on_ice_corsi_pct   AS corsi_pct_5v5,
    m.on_ice_fenwick_pct AS fenwick_pct_5v5,
    m.on_ice_xgoals_pct  AS xgoals_pct_5v5
FROM core.nhl_skater_season s
LEFT JOIN core.moneypuck_skater_season m
       ON m.player_id = s.player_id
      AND m.season_id = s.season_id
      AND m.game_type = s.game_type
      AND m.situation = '5on5'
WHERE s.game_type = 2;
