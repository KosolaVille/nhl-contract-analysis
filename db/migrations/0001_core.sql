-- Core NHL data model, raw API archive and ingest bookkeeping.
-- Schemas:
--   raw  : every API response as received (traceability, replay, change detection)
--   core : normalized NHL data the API and agent read from
--   ops  : ingest runs and detected changes

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS ops;

-- ---------------------------------------------------------------- ops
CREATE TABLE ops.ingest_run (
    run_id       bigserial PRIMARY KEY,
    job          text        NOT NULL,
    started_at   timestamptz NOT NULL DEFAULT now(),
    finished_at  timestamptz,
    status       text        NOT NULL DEFAULT 'running'
                 CHECK (status IN ('running', 'success', 'partial', 'failed')),
    params       jsonb       NOT NULL DEFAULT '{}'::jsonb,
    stats        jsonb       NOT NULL DEFAULT '{}'::jsonb,
    error        text
);

-- Changes detected by the ingest. The contract data service turns these into work items.
CREATE TABLE ops.change_event (
    event_id     bigserial PRIMARY KEY,
    run_id       bigint      REFERENCES ops.ingest_run (run_id),
    entity       text        NOT NULL,          -- 'player', 'team', ...
    entity_id    text        NOT NULL,
    change_type  text        NOT NULL,          -- 'player_added', 'player_team_changed', ...
    old_value    jsonb,
    new_value    jsonb,
    detected_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX change_event_entity_idx ON ops.change_event (entity, entity_id, detected_at DESC);

-- ---------------------------------------------------------------- raw
CREATE TABLE raw.api_response (
    response_id    bigserial PRIMARY KEY,
    run_id         bigint      REFERENCES ops.ingest_run (run_id),
    endpoint       text        NOT NULL,        -- path relative to the API base, e.g. /roster/TOR/current
    http_status    integer     NOT NULL,
    fetched_at     timestamptz NOT NULL DEFAULT now(),
    payload_sha256 text        NOT NULL,
    payload        jsonb       NOT NULL
);
CREATE INDEX api_response_endpoint_idx ON raw.api_response (endpoint, fetched_at DESC);

-- ---------------------------------------------------------------- core
CREATE TABLE core.season (
    season_id          integer PRIMARY KEY CHECK (season_id BETWEEN 19171918 AND 21002101),
    start_year         integer GENERATED ALWAYS AS (season_id / 10000) STORED,
    salary_cap_upper   numeric(12, 0),
    salary_cap_lower   numeric(12, 0),
    league_min_salary  numeric(12, 0),
    cap_source_url     text
);

CREATE TABLE core.team (
    team_abbrev   char(3) PRIMARY KEY,
    nhl_team_id   integer UNIQUE,
    name          text NOT NULL,
    common_name   text,
    conference    text,
    division      text,
    logo_url      text,
    is_active     boolean     NOT NULL DEFAULT true,
    updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE core.player (
    player_id            integer PRIMARY KEY,
    first_name           text NOT NULL,
    last_name            text NOT NULL,
    birth_date           date,
    birth_city           text,
    birth_country        char(3),
    position             char(1) CHECK (position IN ('C', 'L', 'R', 'D', 'G')),
    shoots_catches       char(1) CHECK (shoots_catches IN ('L', 'R')),
    height_cm            smallint,
    weight_kg            smallint,
    headshot_url         text,
    current_team_abbrev  char(3) REFERENCES core.team (team_abbrev),
    is_active            boolean,
    first_seen_at        timestamptz NOT NULL DEFAULT now(),
    updated_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX player_team_idx ON core.player (current_team_abbrev);
CREATE INDEX player_name_idx ON core.player (lower(last_name), lower(first_name));

-- Who was seen on which roster, and when. last_seen_at lagging behind the latest
-- run means the player left the roster (trade, waivers, demotion).
CREATE TABLE core.roster_entry (
    season_id      integer NOT NULL REFERENCES core.season (season_id),
    team_abbrev    char(3) NOT NULL REFERENCES core.team (team_abbrev),
    player_id      integer NOT NULL REFERENCES core.player (player_id),
    sweater_number smallint,
    position       char(1),
    first_seen_at  timestamptz NOT NULL DEFAULT now(),
    last_seen_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (season_id, team_abbrev, player_id)
);

-- One row per player, season, game type, league and stint (sequence) as the API reports it.
CREATE TABLE core.skater_season_stats (
    player_id          integer  NOT NULL REFERENCES core.player (player_id),
    season_id          integer  NOT NULL,
    game_type          smallint NOT NULL,      -- 2 = regular season, 3 = playoffs
    league             text     NOT NULL,
    sequence           smallint NOT NULL,
    team_name          text,
    games_played       smallint,
    goals              smallint,
    assists            smallint,
    points             smallint,
    plus_minus         smallint,
    pim                smallint,
    shots              smallint,
    pp_goals           smallint,
    pp_points          smallint,
    sh_goals           smallint,
    gw_goals           smallint,
    toi_per_game_sec   integer,
    faceoff_win_pct    numeric(6, 4),
    shooting_pct       numeric(6, 4),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (player_id, season_id, game_type, league, sequence)
);

CREATE TABLE core.goalie_season_stats (
    player_id          integer  NOT NULL REFERENCES core.player (player_id),
    season_id          integer  NOT NULL,
    game_type          smallint NOT NULL,
    league             text     NOT NULL,
    sequence           smallint NOT NULL,
    team_name          text,
    games_played       smallint,
    games_started      smallint,
    wins               smallint,
    losses             smallint,
    ot_losses          smallint,
    shots_against      integer,
    goals_against      integer,
    goals_against_avg  numeric(6, 3),
    save_pct           numeric(6, 4),
    shutouts           smallint,
    toi_sec            integer,
    updated_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (player_id, season_id, game_type, league, sequence)
);

CREATE TABLE core.game (
    game_id          bigint PRIMARY KEY,
    season_id        integer  NOT NULL,
    game_type        smallint NOT NULL,
    game_date        date     NOT NULL,
    start_time_utc   timestamptz,
    venue            text,
    home_team        char(3)  NOT NULL REFERENCES core.team (team_abbrev),
    away_team        char(3)  NOT NULL REFERENCES core.team (team_abbrev),
    home_score       smallint,
    away_score       smallint,
    game_state       text,                     -- FUT, LIVE, FINAL, OFF ...
    last_period_type text,                     -- REG, OT, SO
    updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX game_date_idx ON core.game (game_date);
CREATE INDEX game_home_idx ON core.game (home_team, game_date);
CREATE INDEX game_away_idx ON core.game (away_team, game_date);

CREATE TABLE core.team_standing (
    snapshot_date  date    NOT NULL,
    team_abbrev    char(3) NOT NULL REFERENCES core.team (team_abbrev),
    season_id      integer NOT NULL,
    games_played   smallint,
    wins           smallint,
    losses         smallint,
    ot_losses      smallint,
    points         smallint,
    goals_for      smallint,
    goals_against  smallint,
    PRIMARY KEY (snapshot_date, team_abbrev)
);

-- Per-60 rates for NHL regular season: the input features for the fair value model.
CREATE VIEW core.v_skater_rates AS
SELECT
    s.player_id,
    p.first_name,
    p.last_name,
    p.position,
    s.season_id,
    sum(s.games_played)                                        AS games_played,
    sum(s.goals)                                               AS goals,
    sum(s.points)                                              AS points,
    sum(s.games_played * s.toi_per_game_sec)                   AS toi_sec,
    round(sum(s.points)::numeric * 3600
          / nullif(sum(s.games_played * s.toi_per_game_sec), 0), 3) AS points_per_60,
    round(sum(s.goals)::numeric * 3600
          / nullif(sum(s.games_played * s.toi_per_game_sec), 0), 3) AS goals_per_60
FROM core.skater_season_stats s
JOIN core.player p USING (player_id)
WHERE s.league = 'NHL' AND s.game_type = 2
GROUP BY s.player_id, p.first_name, p.last_name, p.position, s.season_id;

-- Salary cap figures used to normalize cap hits (cap hit as % of the upper limit).
-- Source: NHL.com, "NHL, NHLPA announce team payroll ranges for next 3 seasons through 2027-28"
-- and the 2026 CBA details (league minimum salary).
INSERT INTO core.season (season_id, salary_cap_upper, salary_cap_lower, league_min_salary, cap_source_url) VALUES
    (20252026,  95500000, 70600000, 775000, 'https://www.nhl.com/news/nhl-nhlpa-announce-team-payroll-ranges-for-next-3-seasons-through-2027-28'),
    (20262027, 104000000, 76900000, 850000, 'https://www.nhl.com/news/nhl-nhlpa-announce-team-payroll-ranges-for-next-3-seasons-through-2027-28'),
    (20272028, 113500000, 83900000, 900000, 'https://www.nhl.com/news/nhl-nhlpa-announce-team-payroll-ranges-for-next-3-seasons-through-2027-28');
