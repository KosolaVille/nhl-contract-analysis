-- Q1/Q3 (Ville, 2026-12-10): value the current season as GAR earned so far plus a
-- projection for the rest, and show the season so far next to the projection.
ALTER TABLE model.contract_value
    ADD COLUMN realized_gar     numeric(8, 3),   -- GAR earned this season so far
    ADD COLUMN realized_toi_sec numeric(10, 1),
    ADD COLUMN gar_full         numeric(8, 3),   -- full-season projection (later years)
    ADD COLUMN season_progress  numeric(5, 4);   -- share of the league's games played
