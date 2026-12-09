-- Salary cap history 2015-16 .. 2024-25, needed to express a cap hit as % of the cap
-- in the season the contract was signed (valuation model, phase 3).
--
-- Upper limits: league announcements, cross-checked against
--   https://sportsfoundation.org/nhl-salary-cap/ and https://lnodek.com/nhl/game-data/salary-cap/
-- Lower limits: same sources, published there from 2019-20 on; earlier floors are left NULL.
-- League minimum salary: 2012 CBA summary of terms (2015-16 .. 2021-22) and the 2020 MOU
--   figures (2022-23 .. 2024-25, https://www.pensionplanpuppets.com/nhl-cba-facts-and-figures-minimum-salary-playoff-bonuses-elc-salary/).
-- Rows may already exist (the ingest creates bare season rows), so update on conflict.
INSERT INTO core.season (season_id, salary_cap_upper, salary_cap_lower, league_min_salary, cap_source_url) VALUES
    (20152016, 71400000,     NULL, 575000, 'https://sportsfoundation.org/nhl-salary-cap/'),
    (20162017, 73000000,     NULL, 575000, 'https://sportsfoundation.org/nhl-salary-cap/'),
    (20172018, 75000000,     NULL, 650000, 'https://www.nhl.com/news/nhl-team-payroll-range-announced-289977048'),
    (20182019, 79500000,     NULL, 650000, 'https://sportsfoundation.org/nhl-salary-cap/'),
    (20192020, 81500000, 60200000, 700000, 'https://sportsfoundation.org/nhl-salary-cap/'),
    (20202021, 81500000, 60200000, 700000, 'https://sportsfoundation.org/nhl-salary-cap/'),
    (20212022, 81500000, 60200000, 750000, 'https://sportsfoundation.org/nhl-salary-cap/'),
    (20222023, 82500000, 61000000, 750000, 'https://lnodek.com/nhl/game-data/salary-cap/'),
    (20232024, 83500000, 61700000, 775000, 'https://lnodek.com/nhl/game-data/salary-cap/'),
    (20242025, 88000000, 65000000, 775000, 'https://lnodek.com/nhl/game-data/salary-cap/')
ON CONFLICT (season_id) DO UPDATE
   SET salary_cap_upper  = EXCLUDED.salary_cap_upper,
       salary_cap_lower  = EXCLUDED.salary_cap_lower,
       league_min_salary = EXCLUDED.league_min_salary,
       cap_source_url    = EXCLUDED.cap_source_url;
