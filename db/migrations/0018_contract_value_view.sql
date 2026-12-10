-- Value views (Ville, 2026-12-10): the same contract judged on different questions.
--   season   = this season's own play at its pace, vs this season's cap hit
--   contract = the whole contract (played seasons + projection), later PR
--   to_date  = the seasons played under this contract, later PR
-- model.contract_value stays the projection the views build on.
CREATE TABLE model.contract_value_view (
    contract_id     bigint  NOT NULL REFERENCES contracts.contract (contract_id) ON DELETE CASCADE,
    season_id       integer NOT NULL,
    view            text    NOT NULL CHECK (view IN ('season', 'contract', 'to_date')),
    player_id       integer NOT NULL,
    cap_hit         numeric(14, 0) NOT NULL,   -- the cap hit(s) the value is set against
    gar             numeric(8, 3)  NOT NULL,
    gar_low         numeric(8, 3)  NOT NULL,
    gar_high        numeric(8, 3)  NOT NULL,
    value           numeric(14, 0) NOT NULL,
    value_low       numeric(14, 0) NOT NULL,
    value_high      numeric(14, 0) NOT NULL,
    surplus         numeric(14, 0) NOT NULL,
    category        text NOT NULL
        CHECK (category IN ('Bargain', 'Good value', 'Fair', 'Overpay', 'Dead money')),
    seasons         numeric(5, 2)  NOT NULL DEFAULT 1,  -- seasons covered (per-season surplus)
    toi_sec         numeric(10, 1),
    factors         jsonb NOT NULL,
    components      jsonb NOT NULL,
    built_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (contract_id, season_id, view)
);
CREATE INDEX contract_value_view_idx ON model.contract_value_view (season_id, view, surplus);

GRANT SELECT ON model.contract_value_view TO nhl_readonly;
