-- Who played in each finished game (NHL boxscore): the lineups on the team pages and the
-- game forecasts read it. Loaded by `nhl-ingest boxscores`, a whole game at a time.
CREATE TABLE core.game_player (
    game_id        bigint   NOT NULL REFERENCES core.game (game_id) ON DELETE CASCADE,
    team_abbrev    char(3)  NOT NULL REFERENCES core.team (team_abbrev),
    player_id      integer  NOT NULL,            -- may not be in core.player (never on a roster we read)
    name           text     NOT NULL,            -- as the boxscore gives it: "M. Crozier"
    sweater_number smallint,
    position       char(1)  NOT NULL CHECK (position IN ('C', 'L', 'R', 'D', 'G')),
    toi_sec        integer  NOT NULL,            -- 0 = the goalie who stayed on the bench
    starter        boolean  NOT NULL DEFAULT false,  -- goalies only
    shots_against  smallint,                     -- goalies only
    goals_against  smallint,
    updated_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (game_id, player_id)
);
CREATE INDEX game_player_team_idx ON core.game_player (team_abbrev, game_id);

GRANT SELECT ON core.game_player TO nhl_readonly;
