# 3. Contract records require human approval

Status: accepted

## Context
Contract data comes from news articles and announcements. An LLM can extract structured
records, but extraction errors would corrupt the model's training target.

## Decision
LLM extractions land in `contracts.extraction` with per-field confidence, are checked by
rule-based validation (`nhl_contracts.validation`), and enter `contracts.contract` only after
a reviewer approves them in `contracts.review_item`. The database enforces non-overlapping
contracts, and a trigger writes every change to `contracts.audit_log`.

## Consequences
- Slower data entry, but every contract has a source, an approver and a history.
- The approval queue is a natural place to show uncertain fields to the reviewer.
