# 2. One repository, uv workspace, one package per service

Status: accepted

## Context
Ingest, API, UI, contract service and agent share a database and some code.

## Decision
A single repository with a uv workspace. Shared code lives in `libs/nhl-core`.
The contract data service is `services/contracts/` in the same repo and database.
One Dockerfile builds any service with `--build-arg PACKAGE=...`.

## Consequences
- One lock file, one CI pipeline, atomic changes across schema and services.
- Services stay separately deployable as their own containers.
