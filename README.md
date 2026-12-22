# FairPuck

**Is that NHL contract worth it?** FairPuck estimates what every NHL contract is worth
on the ice and compares it with the player's cap hit.

**Live site: [fairpuck.com](https://fairpuck.com)**

![FairPuck home page](docs/images/home.jpg)

FairPuck is a one-person, non-commercial side project. It runs the whole pipeline that a
product like this needs: daily data ingest, a statistical valuation model with a
backtest, a read-only API, a React front end and a hardened production server that
deploys itself.

## What it does

- **Contract value.** Every skater contract gets a dollar value from on-ice impact, compared with
  its cap hit. The page shows a category (Bargain, Good value, Fair, Overpay, Dead money), an
  uncertainty interval and the three or four factors behind the number.
- **Three views of the same contract:** this season, the whole contract with an aging
  curve, and the contract so far.
- **Break-even.** What a player has to produce each season for his contract to be fair,
  and how many comparable players got there.
- **Teams.** Rosters, cap sheet, five-season cap outlook and a team grade.
- **Players.** Season history charts, player cards and side-by-side comparison of up to three players.
- **Upcoming free agents.** A projected next contract for each pending RFA and UFA.
- **Goalies.** A separate model built on goals saved above expected (GSAx) by shot danger.

<table>
  <tr>
    <td><img src="docs/images/player.png" alt="Player page with contract value card" /></td>
    <td><img src="docs/images/team.png" alt="Team page with cap outlook" /></td>
  </tr>
  <tr>
    <td><img src="docs/images/cards.jpg" alt="Player cards" /></td>
    <td><img src="docs/images/mobile.png" alt="Home page on a phone" width="260" /></td>
  </tr>
</table>

## How the model works

1. **GAR (goals above replacement)** per skater and season from MoneyPuck expected-goals
   data: even-strength offence and defence (on-ice vs. the team without him), finishing,
   power play, penalty kill, penalties and puck management. On-ice effects are shared
   between the players on the ice.
2. **Projection.** Recent seasons are weighted by how well each component repeats from season to season,
   and an aging curve carries the projection through the contract.
3. **Dollars.** The model fits what the league actually pays per goal of impact,
   separately for forwards and defencemen, and turns projected GAR into a fair cap hit
   with an uncertainty interval.
4. **Backtest gate.** A new idea goes in only if it beats the current model in at least
   5 of 8 seasons (2018-19 to 2025-26). For example, a 5v5 RAPM (ridge regression over
   NHL shift and play-by-play data) was built and tested this way, and was left out because it did not pass.

The full write-up is on the site: [fairpuck.com/methodology](https://fairpuck.com/methodology).
Model notes: [docs/model-gar.md](docs/model-gar.md).

## Architecture

```mermaid
flowchart LR
    V([Visitor]) --> CF[Cloudflare<br/>DNS, TLS, WAF, Access]
    CF -->|mTLS + origin secret| CA[Caddy]
    subgraph Server [Hetzner VM, Docker Compose]
        CA --> FE[React site<br/>nginx]
        FE -->|/api| API[FastAPI<br/>read-only role]
        CA --> AD[Admin<br/>Streamlit]
        API --> DB[(PostgreSQL)]
        AD --> DB
        JOB[Nightly job<br/>ingest + model] --> DB
    end
    NHL[(NHL API)] --> JOB
    MP[(MoneyPuck)] --> JOB
    GH[GitHub main<br/>green CI] -. pulled every 5 min .-> Server
```

**Design choices**

- **One governed source of truth.** The site and the model read the project's own
  database, never the NHL API directly. Every raw API response is archived with a
  SHA-256 hash, so every number can be traced back to the response it came from.
- **Least privilege.** The public API logs in as a read-only database role with a
  statement timeout. Only Caddy publishes a port, and it accepts only Cloudflare
  (client certificate plus a secret header). The admin area also sits behind Cloudflare Access.
- **A human approves the data.** Contract records are collected from public
  announcements with their sources. Rule checks validate them, and a person approves each one before it is used.
  The database rejects overlapping contracts and keeps an audit log.
- **Pull-based deploys.** The server polls GitHub, deploys a commit only when its CI is
  green, smoke-tests it and rolls back on failure. No deploy keys live in GitHub.

More: [docs/architecture.md](docs/architecture.md) · [docs/deploy.md](docs/deploy.md) ·
[decision records](docs/decisions/).

## Tech stack

| Area | Tools |
|---|---|
| Data and model | Python 3.12, uv workspace, httpx, pandas, NumPy, scikit-learn |
| Storage | PostgreSQL 16, plain SQL migrations with checksums |
| API | FastAPI, Pydantic |
| Front end | React, TypeScript, Vite, d3-geo |
| Admin | Streamlit |
| Ops | Docker Compose, Caddy, nginx, Cloudflare, Hetzner, GitHub Actions |
| Quality | pytest (unit + integration against real Postgres), Vitest, Ruff, shellcheck |

## Built with AI agents

I designed and directed the project, made the modelling and product decisions, reviewed
the work and ran it in production. Most of the code was written by AI coding agents
(Claude Code, with Codex and Gemini for some tasks), working from written specs, decision records
and an automated review step. The working rules for the agents are in
[AGENTS.md](AGENTS.md) and [CLAUDE.md](CLAUDE.md).

## Run it locally

```bash
cp .env.example .env          # set the passwords
docker compose up --build     # database, migrations, first ingest, API and site
```

| Service | URL |
|---|---|
| Site | http://localhost:3000 |
| API docs | http://localhost:8000/docs |
| Admin | http://localhost:8502 (`docker compose up -d admin`) |

The first ingest takes a few minutes because the NHL client is rate-limited on purpose.
Model commands, contract import and data backfills: [docs/development.md](docs/development.md).

## Repository layout

```
services/frontend/    React public site
services/api/         FastAPI, read-only
services/ingest/      NHL and MoneyPuck ingest (nhl-ingest)
services/model/       GAR, valuation, aging, break-even, goalie model, backtests (nhl-model)
services/contracts/   contract import and validation (nhl-contracts)
services/admin/       contract review and approval
libs/nhl-core/        shared settings, DB helpers, migration runner
db/migrations/        SQL schema
deploy/               production compose overlay, Caddy, deploy and backup scripts
data/contracts/       contract records with sources, one file per team + signed extensions (EXT_*)
tests/integration/    pipeline and API tests against PostgreSQL
docs/                 architecture, model, data sources, decisions, runbook
```

## Data and credits

- **NHL** public web and stats APIs: rosters, stats, schedules, standings, shift charts.
  Unofficial; used for non-commercial purposes. All NHL data belongs to the NHL.
- **[MoneyPuck](https://moneypuck.com/data.htm)**: expected goals and shot data,
  free for non-commercial use with credit. Advanced stats courtesy of MoneyPuck.com.
- **Contracts**: team announcements and news reports, two independent sources where
  possible. No scraping of commercial cap sites.
- **Map**: [Natural Earth](https://www.naturalearthdata.com/) (public domain).

FairPuck is not affiliated with the NHL, its teams or the NHLPA. Team names and logos
are trademarks of their owners. Details: [docs/data-sources.md](docs/data-sources.md).

## License

Code: MIT, see [LICENSE](LICENSE). Skills in `.claude/skills/` are MIT-licensed by Matt Pocock.
