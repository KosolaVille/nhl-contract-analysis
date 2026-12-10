-- E (Ville, 2026-12-10): "Good value" sits between Bargain and Fair: a surplus of at least
-- 2 M$ that is at least 60 % likely, outside the position's top 10 %.
ALTER TABLE model.contract_value DROP CONSTRAINT contract_value_category_check;
ALTER TABLE model.contract_value ADD CONSTRAINT contract_value_category_check
    CHECK (category IN ('Bargain', 'Good value', 'Fair', 'Overpay', 'Dead money'));
