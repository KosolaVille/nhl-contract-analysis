-- Which GAR definition the saved model.skater_gar rows were built with (only the options
-- that differ from the model default), so an eval run can tell a candidate GAR build from
-- the baseline (Ville 2026-12-10, D offence floor).
CREATE TABLE model.gar_build (
    season_id  integer     PRIMARY KEY,
    params     jsonb       NOT NULL DEFAULT '{}',
    built_at   timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT ON model.gar_build TO nhl_readonly;
