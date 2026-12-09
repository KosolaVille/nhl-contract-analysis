-- Read-only group role. The API and the agent's SQL tool log in with a member of this role,
-- so a bad query (or a prompt-injected one) cannot change data.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nhl_readonly') THEN
        CREATE ROLE nhl_readonly NOLOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA core, contracts, ops TO nhl_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA core, contracts, ops TO nhl_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA core, contracts, ops GRANT SELECT ON TABLES TO nhl_readonly;
-- raw.* is intentionally not readable: it is an archive, not an interface.
