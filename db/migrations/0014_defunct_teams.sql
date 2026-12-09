-- Contracts keep the team that signed them. Some still in force were signed by a franchise
-- that no longer plays (Arizona -> Utah, 2024), so its abbreviation must exist as a team.
-- No conference: the public team lists only show teams with one.
INSERT INTO core.team (team_abbrev, name, common_name, is_active)
VALUES ('ARI', 'Arizona Coyotes', 'Coyotes', false)
ON CONFLICT (team_abbrev) DO NOTHING;
