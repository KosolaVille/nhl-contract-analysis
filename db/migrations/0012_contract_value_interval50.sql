-- Q21 (Ville, 2026-12-09): the category comes from the 50 % interval; the 90 % one stays.
ALTER TABLE model.contract_value
    ADD COLUMN value_low50  numeric(12, 0),
    ADD COLUMN value_high50 numeric(12, 0);
