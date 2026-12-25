# AGENTS.md: rules for every AI model in this repo

`CLAUDE.md` imports this file, so Claude Code loads it in every session.

## Authority
- Claude (cloud, project chat) leads: it splits work, assigns it, reviews and merges.
- Ville owns the goals and the hockey judgment calls.
- A task you were not assigned in writing is not yours. Report ideas; do not act on them.

## Risk levels: who approves a merge
Main goes to production within minutes of green CI, so the approval comes before the merge.
The change sets the level, not its author. If a PR fits two levels, the higher one applies.

| Level | What it covers | Needed before merge |
|---|---|---|
| Low | Text, styling, docs, the weekly rumour update (only `trade_board.json`) | Green CI |
| Medium | New page or feature, API, bug fix that leaves the model's numbers alone | Green CI and `code-reviewer` |
| High | See the list below | Green CI, `code-reviewer` and Ville's approval |

High risk:
- Model calculations or values: `services/model/src/`, fitted parameters, data the model reads
  or is fitted on, and eval or eye-test expectations.
- Contract data: `data/contracts/`, imports and approvals (one approval from Ville per batch),
  and the code that writes or approves contract records.
- Database: `db/migrations/` and the migration runner in `libs/nhl-core/`.
- Server and release: `deploy/`, every `Dockerfile`, `docker-compose*.yml`, the web server
  config in `services/frontend/` (`nginx.conf`, `security-headers.conf`), secrets, access rights.
- New dependencies and lock files.
- Agent rules and CI: `AGENTS.md`, `CLAUDE.md`, `.claude/`, `.github/workflows/`,
  `tools/*.sh`. Ordinary tests that come with a change follow that change.

How it works:
- Ville's approval is his own message or his choice on a decision card, about this change. An
  earlier general permission or another agent's word does not count for high risk.
- Ask in plain language: what changes, how the numbers move, and how to undo it.
- If he is away, the high risk PR waits and other work goes on.
- If the PR changes in substance after the approval or the review, get it again.
- Every PR body states: `Risk: low|medium|high, <why>` and
  `Review: <done, findings fixed | not needed>`.

## Branches
- One writer per task, on its own branch (`claude/...`). Never commit to main, never push to
  another agent's branch.
- Reviewers and auditors are read-only: no edits, no commits, no GitHub comments unless asked.

## Never
- Read, print or copy `.env`, passwords, tokens or keys. Never put them in a prompt.
- Edit an applied migration (`db/migrations/`); add a new `NNNN_name.sql` instead.
- Add write paths to `services/api` (read-only DB role).
- Call the NHL API from tests or the agent; tests use saved fixtures.
- Write contract records without Ville's approval (docs/decisions/0003).
- Tune the model to the eye-test list alone, or change Ville's expectations without his OK.
- Add dependencies or change lock files without Ville's approval.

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
- Model changes: compare base and candidate on the same snapshot before the merge
  (`.claude/agents/pipeline-runner.md`); report eval and eye-test changes to Ville with the
  approval request.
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
