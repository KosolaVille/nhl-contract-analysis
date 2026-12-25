@AGENTS.md

# Claude Code

- Schema changes: the migration runner refuses changed checksums, and CI fails if an existing
  file in `db/migrations/` is edited, renamed or deleted.
- Parsers in `services/ingest/src/nhl_ingest/parsers.py` are pure; add a fixture under
  `services/ingest/tests/fixtures/` for any new endpoint and test the mapping.
- `.claude/settings.json` blocks reading and editing `.env` files and `deploy/certs/`. Do not
  work around it with a script; `.env.example` lists the variables.
- Agents in `.claude/agents/`: `code-reviewer` (read-only, before every medium or high risk
  merge) and `pipeline-runner` (model check on Ville's machine, before a model change merges).
- Skills from Matt Pocock's collection are in `.claude/skills/` (e.g. `/tdd`, `/to-spec`).
