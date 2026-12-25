-- Second version of the skaters' next contract (Ville, 2026-12-25): the likely deal is
-- priced for each length, with the range half of such deals ended up in. NULL for goalies
-- and whenever the first version (nearest signed deals) is in use.
ALTER TABLE model.next_contract
    ADD COLUMN likely_by_term jsonb,            -- [{term, aav}]
    ADD COLUMN likely_low     numeric(14, 0),
    ADD COLUMN likely_high    numeric(14, 0),
    ADD COLUMN deserved_star  numeric(14, 0),   -- superstar premium within deserved_aav
    -- The likely deal if he stays with his team, and with a new one (for an RFA an offer
    -- sheet; NULL when he is not worth one).
    ADD COLUMN likely_stay_aav  numeric(14, 0),
    ADD COLUMN likely_stay_term smallint,
    ADD COLUMN likely_new_aav   numeric(14, 0),
    ADD COLUMN likely_new_term  smallint,
    -- Reported talks the likely deal takes into account, and what the model alone said:
    -- {refused, asked, years, as_of, sources, model_aav, model_term}. NULL: none reported.
    ADD COLUMN likely_reported  jsonb;

ALTER TABLE model.forecast_next_contract
    ADD COLUMN likely_by_term jsonb,
    ADD COLUMN likely_low     numeric(14, 0),
    ADD COLUMN likely_high    numeric(14, 0),
    ADD COLUMN deserved_star  numeric(14, 0),
    ADD COLUMN likely_stay_aav  numeric(14, 0),
    ADD COLUMN likely_stay_term smallint,
    ADD COLUMN likely_new_aav   numeric(14, 0),
    ADD COLUMN likely_new_term  smallint,
    ADD COLUMN likely_reported  jsonb;

-- Every deal since 2024-25 predicted from earlier deals only, in dollars:
-- {n, mae, mae_known_term, mae_first, bias, mae_term, passed}. NULL: not run.
ALTER TABLE model.next_contract_test ADD COLUMN walk_forward jsonb;
