-- The rest of the season for the trade simulator (Ville 2026-12-25): how a trade changes the
-- teams' chances to make the playoffs. Built by `nhl-model game-forecast` every morning.
CREATE TABLE model.season_outlook (
    season_id   integer      PRIMARY KEY,
    built_at    timestamptz  NOT NULL DEFAULT now(),
    -- Teams, players and the games left; see services/model/src/nhl_model/season_outlook.py.
    detail      jsonb        NOT NULL
);

-- The chances of each day, kept so they can be compared with how the season ends.
CREATE TABLE model.playoff_chance (
    season_id    integer       NOT NULL,
    as_of        date          NOT NULL,
    team_abbrev  char(3)       NOT NULL REFERENCES core.team (team_abbrev),
    chance       numeric(5, 4) NOT NULL CHECK (chance BETWEEN 0 AND 1),
    PRIMARY KEY (season_id, as_of, team_abbrev)
);

GRANT SELECT ON model.season_outlook, model.playoff_chance TO nhl_readonly;
