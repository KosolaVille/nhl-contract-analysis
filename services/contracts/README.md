# Contract data service

Keeps `contracts.*` up to date without scraping and without letting unreviewed AI output
into the database.

## Flow

1. **Change detection.** The ingest writes `ops.change_event` rows (`player_added`,
   `player_team_changed`). This service turns them, plus expiring contracts, into
   `contracts.work_item` rows (one open item per player and kind).
2. **AI-assisted entry.** A reviewer attaches a source (news article, press release). An LLM
   extracts player, cap hit, term, start season, RFA/UFA status and clauses into
   `contracts.extraction` with a confidence per field, token counts, cost and latency.
3. **Validation** (`nhl_contracts.validation`, done): player exists, cap hit between the
   league minimum and 20 % of the upper limit, term within CBA limits (8/7 years before the
   2026 CBA, 7/6 after), no overlap with existing contracts.
4. **Approval queue.** `contracts.review_item`; nothing is written to `contracts.contract`
   without a reviewer. Low-confidence fields are highlighted.
5. **Provenance and history.** `contracts.source` (URL, publisher, retrieved at, hash),
   `approved_by`, and `contracts.audit_log` via trigger.
6. **Source adapters.** Pluggable inputs (manual, article, later a licensed API).

## Status

- [x] Schema (`db/migrations/0002_contracts.sql`)
- [x] Validation rules + tests
- [x] Work item generation from change events (`nhl_contracts.workqueue`)
- [x] Approval queue: submit, approve (re-validates, records approver and source), reject
      (`nhl_contracts.review`)
- [x] CLI: `nhl-contracts sync | queue | approve ID --reviewer NAME | reject ID --reviewer NAME`
- Work items, the approval queue and approver names are admin data: the public API does not
  serve them. Use the CLI or the admin app.
- [ ] LLM extraction (Claude, structured output)
- [ ] Write API for review decisions (separate from the read-only API) and Streamlit review page

## Usage

```bash
docker compose run --rm contracts nhl-contracts sync    # after an ingest run
docker compose run --rm contracts nhl-contracts queue
docker compose run --rm contracts nhl-contracts approve 12 --reviewer Ville --note "matches press release"
```
