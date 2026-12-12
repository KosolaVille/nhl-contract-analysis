# CLAUDE.md

Guidance for Claude Code in this repository.

Shared rules for every model (Claude, Codex, Gemini) are in `AGENTS.md`; read it first.
Task cards for Codex and Gemini are in `docs/agent-tasks/`.

- Python 3.12+, uv workspace. Install: `uv sync --all-packages`.
- Tests: `uv run pytest`. Integration tests need `TEST_DATABASE_URL` (a Postgres superuser URL).
- Lint/format: `uv run ruff check . && uv run ruff format .`
- Schema changes: add a new `db/migrations/NNNN_name.sql`. Never edit an applied migration;
  the runner refuses changed checksums.
- Parsers in `services/ingest/src/nhl_ingest/parsers.py` are pure; add a fixture under
  `services/ingest/tests/fixtures/` for any new endpoint and test the mapping.
- Do not call the NHL API from tests or from the agent. The agent reads the database only.
- The API uses the read-only role; keep write paths out of `services/api`.
- Contract records are never written without an approver (see docs/decisions/0003).
- Skills from Matt Pocock's collection are in `.claude/skills/` (e.g. `/tdd`, `/to-spec`).
