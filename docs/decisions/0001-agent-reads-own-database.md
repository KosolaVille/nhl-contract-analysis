# 1. The agent reads the project database, not the NHL API

Status: accepted

## Context
The agent needs player and team data to answer questions. It could call the NHL API directly.

## Decision
The agent only queries our PostgreSQL through tools, using a read-only role.

## Consequences
- Answers are reproducible and traceable to stored snapshots (`raw.api_response`).
- No exposure to the unofficial API's rate limits or format changes at question time.
- Data quality rules are applied once, in the ingest.
- Data is as fresh as the last ingest run; the API exposes `latest_ingest` so the agent can say so.
