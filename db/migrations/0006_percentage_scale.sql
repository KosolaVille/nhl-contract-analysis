-- Some non-NHL season rows report percentages on a 0-100 scale (e.g. shootingPctg 20.6)
-- while NHL rows use fractions (0.206). The parser now normalizes to fractions; fix rows
-- already stored. Unchanged payloads are not re-parsed, so this cannot be left to the ingest.
UPDATE core.skater_season_stats SET shooting_pct = shooting_pct / 100 WHERE shooting_pct > 1;
UPDATE core.skater_season_stats SET faceoff_win_pct = faceoff_win_pct / 100 WHERE faceoff_win_pct > 1;
UPDATE core.goalie_season_stats SET save_pct = save_pct / 100 WHERE save_pct > 1;
