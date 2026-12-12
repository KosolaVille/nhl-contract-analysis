-- Photos for the player cards (nhl-ingest images).
--
-- NHL serves an action shot for every player id, but for players without one it returns a
-- wide photo of a team's arena instead of a 404 (checked 2026-12-11: 152 of 819 current
-- players). Such a placeholder is recognised by its bytes: the same SHA-1 served for two or
-- more players. Known placeholder hashes are kept, so a later run also catches a team's
-- placeholder that only one player gets.
--
-- For players without a real action shot, a freely licensed photo from Wikimedia Commons
-- (found through Wikidata P3522, NHL.com player ID) is used, with its author and licence.

CREATE TABLE core.action_shot_placeholder (
    sha1           text PRIMARY KEY,
    first_seen_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE core.player_image (
    player_id         integer PRIMARY KEY REFERENCES core.player (player_id),
    action_sha1       text,
    action_status     text NOT NULL CHECK (action_status IN ('real', 'placeholder', 'missing')),
    commons_file      text,
    commons_url       text,          -- thumbnail ~900 px wide, for the card
    commons_page_url  text,          -- the file's page on Commons, for the credit link
    commons_author    text,
    commons_license   text,
    commons_rejected  text,          -- why a Commons file found for the player was not used
    checked_at        timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT ON core.action_shot_placeholder, core.player_image TO nhl_readonly;
