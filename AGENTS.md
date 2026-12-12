# AGENTS.md — rules for every AI model in this repo

Applies to Claude, OpenAI Codex and Google Gemini (Antigravity). CLAUDE.md points here.
Task cards live in `docs/agent-tasks/`; read your card before you start.

## Authority
- Claude (cloud, project chat) leads: it splits work, assigns it, reviews and merges.
- Ville owns the goals and the hockey judgment calls. Only Ville approves contract records.
- A task you were not assigned in writing is not yours. Report ideas; do not act on them.

## Ownership and branches
- One writer per task. The task card names: base SHA, branch, allowed paths, acceptance criteria.
- Branch prefixes: `claude/`, `codex/`, `gemini/`. Never commit to main, never push to another
  model's branch.
- Codex and Gemini work on Ville's machine in a separate worktree under `projektit/worktrees/`.
  The local Claude commits and pushes their work unchanged; it does not edit it.
- Touch only the allowed paths. If the fix needs another path, stop and hand over the failing case.
- Codex and Gemini do not commit or push themselves.
- Reviewers and auditors are read-only: no edits, no commits, no GitHub comments unless asked.

## Never
- Read, print or copy `.env`, passwords, tokens or keys. Never put them in a prompt.
- Edit an applied migration (`db/migrations/`); add a new `NNNN_name.sql` instead.
- Add write paths to `services/api` (read-only DB role).
- Call the NHL API from tests or the agent; tests use saved fixtures.
- Write contract records without a human approver (docs/decisions/0003).
- Tune the model to the eye-test list alone, or change Ville's expectations without his OK.
- Add dependencies or change lock files unless the task card allows it.

## Repo map and checks
- uv workspace, Python 3.12: `uv sync --all-packages`, `uv run pytest`,
  `uv run ruff check . && uv run ruff format .`
- Frontend (React + Vite, `services/frontend`): `npm ci`, `npm test`, `npm run build`.
- Services: ingest (pure parsers + fixtures), model (GAR, valuation, backtest, eval), api
  (FastAPI, read-only), frontend (React), admin and web (Streamlit), contracts, agent.
- Acceptance tests written from a spec go in `services/<name>/tests/acceptance/`.
- Integration tests need `TEST_DATABASE_URL` (disposable Postgres).

## Valuation and eval
- Views: contract, season, to_date. State units (GAR vs dollars, per-60 vs totals) and the
  as-of cutoff.
- Model changes: compare base and candidate on the same snapshot; report eval and eye-test changes.
- A backtest for target season t may only use data from seasons before t, fitted parameters
  included.
- Forwards and defencemen each have their own price per goal (the default, Ville 2026-12-10).
  Do not use `--shared-price` or `--d-price-mult` unless the task says so.

## Contract data
- Two independent sources per record, with URL, publication date and the fields each source
  supports.
- Conflicts are listed, not resolved by guessing.

## Evidence format (every report and PR)
- Base and head SHA, commands run, tests passed / skipped.
- Each finding labelled: reproduced / traced / hypothesis, plus what would overturn it.

## Handoff
- When done: head SHA, test results, open questions, and what the next owner must check.
