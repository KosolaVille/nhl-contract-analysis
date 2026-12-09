# Agent layer (planned)

Claude with tool use, answering questions from the project database.

- Tools: `query_stats` (read-only SQL, schema-limited), `compare_players`, `team_form`,
  `predict_fair_value`, `comparable_contracts`.
- Model routing: a small model for simple lookups, a larger one for multi-step analysis.
  Monthly spend cap on the API account.
- Answers cite the numbers they use and state model uncertainty and data freshness.
- Eval set: ~20 questions with expected answers, run in CI against fixture data.
- Cost and latency logged per request.
