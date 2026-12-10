-- Model eval (Ville 2026-12-10): one row per valuation run, so each model change is
-- compared with the last one (eye test, value vs UFA cap hit correlation, categories).
CREATE TABLE model.eval_run (
    run_id     bigserial   PRIMARY KEY,
    season_id  integer     NOT NULL,
    git_sha    text,
    params     jsonb       NOT NULL DEFAULT '{}',  -- value options used (e.g. d_price_mult)
    metrics    jsonb       NOT NULL,
    run_at     timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT ON model.eval_run TO nhl_readonly;
