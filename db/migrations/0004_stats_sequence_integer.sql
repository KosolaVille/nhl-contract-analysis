-- The API uses large sequence numbers for non-NHL season rows (e.g. 10155234 for a
-- junior league season), which overflow smallint and made the whole player's stats fail.
ALTER TABLE core.skater_season_stats ALTER COLUMN sequence TYPE integer;
ALTER TABLE core.goalie_season_stats ALTER COLUMN sequence TYPE integer;
