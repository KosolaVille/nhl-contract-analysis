# NHL Contract Analysis

An NHL analytics platform built as a production-style data and AI system:
a scheduled **Python ingest** loads NHL data into **PostgreSQL**, a read-only
**FastAPI** service exposes it, and a **Streamlit** UI sits on top. Next come an
**AI agent** that answers questions from the project's own database, a **contract
fair-value model**, and a **contract data service** where AI proposes and a human approves.

> Status: early skeleton. Ingest, schema, API, UI and CI work; the agent, models and
> contract workflow are next (see [Roadmap](#roadmap)).

## Quick start

```bash
cp .env.example .env          # change the passwords
docker compose up --build
```

| Service | URL | What it is |
|---|---|---|
| Site | http://localhost:3000 | React public site (nginx, proxies `/api`) |
| UI | http://localhost:8501 | Streamlit (legacy explorer) |
| Admin | http://localhost:8502 | Streamlit contract review (`docker compose up -d admin`) |
| API | http://localhost:8000/docs | FastAPI, OpenAPI docs |
| DB | localhost:5432 | PostgreSQL 16 |

`docker compose up` starts the database, applies migrations, runs one ingest pass
(all 32 teams, a few minutes because the client is rate-limited on purpose) and starts
the API and UI. Re-run the ingest any time:

```bash
docker compose run --rm ingest                                # everything
docker compose run --rm ingest nhl-ingest run --teams TOR,BOS # a subset

# Queue agent-collected contracts, then review them at http://localhost:8502
# (set ADMIN_PASSWORD in .env first)
docker compose --profile tools run --rm contracts nhl-contracts import data/contracts/MIN_20262027.json
docker compose up -d admin

# Season reports for the valuation model (2015-16 onwards)
docker compose run --rm ingest nhl-ingest backfill --to-season 20262027
docker compose run --rm ingest nhl-ingest moneypuck --to-season 20262027
```

## Architecture

```mermaid
flowchart LR
    NHL[(api-web.nhle.com)] -->|httpx, retries,<br/>rate limit| ING[Ingest<br/>Python]
    ING -->|raw JSON + sha256| RAW[(raw.api_response)]
    ING -->|upserts| CORE[(core.*)]
    ING -->|team changes,<br/>new players| OPS[(ops.change_event)]
    OPS --> CDS[Contract data service]
    CDS -->|LLM extraction,<br/>validation| Q[(review queue)]
    Q -->|human approval| CON[(contracts.*)]
    CORE --> API[FastAPI<br/>read-only DB role]
    CON --> API
    API --> UI[Streamlit<br/>later React]
    API --> AG[Claude agent<br/>tool use]
```

More detail: [docs/architecture.md](docs/architecture.md).

### Why it is built this way

- **The agent reads our database, not the NHL API.** The NHL API is unofficial and
  rate-limited; answers must be reproducible and traceable to a stored snapshot.
  This is the same master-data thinking as in PLM integrations: one governed source of truth.
- **Every raw response is archived** with a SHA-256 hash. Unchanged payloads are skipped,
  so re-runs are cheap and every number in the database can be traced to the response it
  came from.
- **Least privilege.** The API and the agent's SQL tool log in as a read-only role with
  `default_transaction_read_only` and a statement timeout. A bad or prompt-injected query
  cannot change data.
- **AI proposes, a human approves, everything is logged.** Contract records extracted by an
  LLM go through rule-based validation and an approval queue; the database itself rejects
  overlapping contracts, and every change is written to an audit log.
- **The UI only talks to the API**, so Streamlit can be swapped for React without backend changes.

Decision records: [docs/decisions/](docs/decisions/).

## Repository layout

```
db/migrations/          SQL migrations (raw, core, ops, contracts schemas)
libs/nhl-core/          shared settings, DB helpers, migration runner (nhl-migrate)
services/ingest/        NHL API client, parsers, upserts, change detection (nhl-ingest)
services/api/           FastAPI, read-only
services/frontend/      React + Vite public site (TypeScript)
services/web/           Streamlit UI
services/admin/         Streamlit admin: contract review and approval
services/model/         model features (nhl-model)
services/contracts/     contract data service (validation rules so far)
services/agent/         Claude agent layer (planned)
tests/integration/      pipeline + API tests against a real PostgreSQL
.claude/skills/         Claude Code skills used in this repo (MIT, Matt Pocock)
```

It is a [uv](https://docs.astral.sh/uv/) workspace: one lock file, one package per service.

## Development

```bash
uv sync --all-packages
uv run pytest                                   # unit tests
TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres uv run pytest  # + integration
uv run ruff check . && uv run ruff format --check .
```

Frontend (Node 22):

```bash
cd services/frontend
npm install
npm run dev        # http://localhost:5173, proxies /api to localhost:8000
npm test && npm run build
```

The home page map is pre-projected into `src/data/mapData.ts` from Natural Earth (public domain).
After changing `src/data/teams.json`, regenerate it with
`node scripts/build-map.mjs <dir with ne_50m_admin_0_countries_lakes.geojson and ne_50m_admin_1_states_provinces_lakes.geojson>`.

Integration tests create and drop their own temporary database and replay saved API
responses from `services/ingest/tests/fixtures/`, so they never call the NHL API.

## Deployment

The public site runs the same Compose stack on one server behind Cloudflare, with
`docker-compose.prod.yml` on top. Merges to `main` deploy themselves after CI. Setup, backups
and security: [docs/deploy.md](docs/deploy.md).

## Data sources

- **NHL web API** (`api-web.nhle.com`): rosters, player stats, schedules, standings.
  Unofficial and undocumented; community reference:
  [Zmalski/NHL-API-Reference](https://github.com/Zmalski/NHL-API-Reference).
  Used for personal, non-commercial purposes. All NHL data belongs to the NHL.
- **NHL stats REST** (`api.nhle.com/stats/rest`): season reports for every skater and
  goalie since 2015-16 (even-strength / power-play / shorthanded points and ice time,
  shot attempts). Same terms as above.
- **[MoneyPuck](https://moneypuck.com/data.htm)**: expected goals, Corsi and Fenwick by
  situation. Free for non-commercial use with credit. Advanced stats courtesy of MoneyPuck.com.
- **Salary cap figures**: [NHL.com](https://www.nhl.com/news/nhl-nhlpa-announce-team-payroll-ranges-for-next-3-seasons-through-2027-28).
- **Map**: [Natural Earth](https://www.naturalearthdata.com/) country and state/province shapes (public domain). Arena locations and team colours are kept in `services/frontend/src/data/teams.json`.
- **Contracts**: not available from the NHL API. Entered through the contract data service
  from public announcements, with source and approver recorded. No scraping of
  commercial cap sites.

Details: [docs/data-sources.md](docs/data-sources.md).

## Roadmap

- [x] Schema, migrations, read-only role
- [x] Ingest with retries, rate limiting, raw archive, change detection
- [x] FastAPI + Streamlit skeleton, CI
- [x] React public site skeleton: player search, player and team pages, standings, league contract list
- [x] Historical season reports since 2015-16 (NHL stats REST + MoneyPuck)
- [ ] Contract data service: work queue, LLM extraction with per-field confidence, approval UI
- [ ] Fair value model: cap hit % of cap vs. expected from prior-season production, age, position, RFA/UFA
- [ ] Aging curve and contract classification (bargain / fair / overpay / dead money)
- [ ] Comparable contracts via vector similarity
- [ ] Claude agent with tool use (`query_stats`, `compare_players`, `comparable_contracts`, ...), eval set, cost & latency logging
- [ ] Game outcome forecasting module
- [ ] Scheduled ingest + deployment to a small VPS
- [ ] MCP server

## Known limitations

The fair value model will not see a team's full cap situation or the market at signing
time (who else was available, how much cap space teams had). Its output is an estimate
with stated uncertainty, not a verdict.

## License

MIT, see [LICENSE](LICENSE). Skills in `.claude/skills/` are MIT-licensed by Matt Pocock.
