# Development

## Setup

```bash
uv sync --all-packages
cp .env.example .env          # set the passwords
docker compose up --build     # database, migrations, first ingest, API, site
```

| Service | URL | What it is |
|---|---|---|
| Site | http://localhost:3000 | React site (nginx, proxies `/api`) |
| API | http://localhost:8000/docs | FastAPI, OpenAPI docs |
| Admin | http://localhost:8502 | Streamlit contract review (`docker compose up -d admin`) |
| DB | localhost:5432 | PostgreSQL 16 |

## Data

```bash
docker compose run --rm ingest                                # everything
docker compose run --rm ingest nhl-ingest run --teams TOR,BOS # a subset

# Season reports for the model (2015-16 onwards)
docker compose run --rm ingest nhl-ingest backfill --to-season 20262027
docker compose run --rm ingest nhl-ingest moneypuck --to-season 20262027

# Player photos (NHL action shots, Wikimedia Commons fallback)
docker compose run --rm ingest nhl-ingest images
```

## Contracts

Contract records are collected from public announcements into `data/contracts/<TEAM>_<season>.json`
(sources included), imported into a review queue and approved in the admin app:

```bash
docker compose --profile tools run --rm contracts nhl-contracts import data/contracts/MIN_20262027.json
docker compose up -d admin
```

See [decisions/0003](decisions/0003-human-approval-for-contracts.md).

## Model

```bash
docker compose --profile tools run --rm model nhl-model gar --to-season 20262027
docker compose --profile tools run --rm model nhl-model value --season 20262027
docker compose --profile tools run --rm model nhl-model backtest
docker compose --profile tools run --rm -v /path/to/history:/history:ro model nhl-model goalie-study --history /history
docker compose --profile tools run --rm model nhl-model calibrate   # read-only: do the 90 % ranges hold
```

`goalie-study` only reads and prints: goalies by age, season-to-season swing, how much data a
verdict needs, and next contracts for goalies. `/history` holds MoneyPuck's older
`goalies.csv` files as `mp_goalies_YYYY.csv` (2008-2014) and `births.csv` (player_id, name,
birth_date) for retired goalies. It never writes the database.

`nhl-model value` puts goalies on the upcoming free agents list with the fade in
`services/model/src/nhl_model/goalie_fade.json`, because the database lacks those older seasons and
birth dates. Refit it once a year, when a season is complete, with
`goalie-study --history /history --save-fade /out/goalie_fade.json` (add a second, writable mount
`-v /path/to/out:/out`), and commit the file. Until then the latest fit in the file is used.

`aging-fit` fits how a projection ages over later contract years, and only reads the database.
Refit it at the same time as the goalies' fade: `aging-fit --history /history --save
/out/later_years.json`, then commit the file to `services/model/src/nhl_model/`. Here `/history`
holds MoneyPuck's older `skaters.csv` files as `mp_skaters_YYYY.csv` (2008-2014) and its
`players_lookup.csv`.

Details: [model-gar.md](model-gar.md).

## Tests and lint

```bash
uv run pytest                                   # unit tests
TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres uv run pytest  # + integration
uv run ruff check . && uv run ruff format --check .
```

Integration tests create and drop their own temporary database and replay saved API
responses from `services/ingest/tests/fixtures/`, so they never call the NHL API.

Front end (Node 22):

```bash
cd services/frontend
npm install
npm run dev        # http://localhost:5173, proxies /api to localhost:8000
npm test && npm run build
```

The home page map is pre-projected into `src/data/mapData.ts` from Natural Earth (public domain).
After changing `src/data/teams.json`, regenerate it with
`node scripts/build-map.mjs <dir with ne_50m_admin_0_countries_lakes.geojson and ne_50m_admin_1_states_provinces_lakes.geojson>`.

## Working with AI agents

Rules shared by every agent, with the risk levels that decide who approves a merge, are in
[../AGENTS.md](../AGENTS.md). Cards and reports from the finished Codex and Gemini trial are in
[agent-tasks/](agent-tasks/). Claude Code skills used in this repo are
in `.claude/skills/` (MIT, Matt Pocock).
