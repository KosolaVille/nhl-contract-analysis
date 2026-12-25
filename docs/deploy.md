# Deploying the public site

How the site goes from this repository to its own domain, and how it is kept running.
Why this setup: [decision 0004](decisions/0004-hosting.md).

```
visitor ── HTTPS ── Cloudflare (DNS, cache, DDoS, Access for admin.) ── HTTPS + client cert ──┐
                                                                                            │
  Hetzner server ─ Caddy :443 ─┬─ frontend (nginx: site, /api proxy, rate limit) ── api ── db
                               └─ admin (Streamlit, contract review) ─────────────────────── db
  systemd timer 04:00 Helsinki ─ backup, nhl-ingest, nhl-model
  systemd timer every 5 min ─ deploy/auto-deploy.sh: new commit on main + all checks green → deploy.sh
```

## Files

| File | Purpose |
| --- | --- |
| `docker-compose.prod.yml` | Production overrides: no open ports except Caddy, required passwords, log rotation |
| `deploy/Caddyfile` | HTTPS with the Cloudflare Origin certificate; only our Cloudflare zone gets through (client certificate + secret header) |
| `deploy/check-env.sh` | Refuses missing or `change-me` secrets and missing certificates |
| `deploy/deploy.sh` | Build, migrate, start, smoke test; rolls the code back on failure |
| `deploy/backup.sh` | `pg_dump` to `/var/backups/nhl`, keeps 14 |
| `deploy/nightly.sh` + `deploy/systemd/` | Nightly backup, ingest (NHL, season reports, MoneyPuck) and model run at 04:00 Finnish time |
| `deploy/morning.sh` | Once a day after 08:00 UTC, when the night's games are over: results, box scores, shots and game forecasts. Started by `auto-deploy.sh`, so it needs no timer of its own |
| `deploy/odds.sh` | Paper bets: bookmaker odds five times a day, then the bets. Also started by `auto-deploy.sh`; does nothing without `ODDS_API_KEY` in `.env` |
| `deploy/server-setup.sh` | One-time server setup (Docker, firewall, SSH keys only, auto updates) |
| `deploy/auto-deploy.sh` + `nhl-autodeploy.timer` | Every 5 min: deploys a new commit on `main` once all its GitHub checks are green; a failed commit is not retried |

## One-time setup

Steps marked **owner** need the owner's identity or card; everything else can be done by
an agent with SSH access.

1. **Owner:** Cloudflare account with two-factor login. Buy the domain in Cloudflare
   Registrar (the domain then uses Cloudflare DNS automatically).
2. **Owner:** Hetzner Cloud account with two-factor login. Create a project.
3. Create an SSH key pair for the server (`ssh-keygen -t ed25519`). Keep the private key
   off GitHub. Deploys are pulled by the server, so GitHub holds no key to the server.
4. Hetzner: create the server: Ubuntu 24.04, Helsinki, CX23 (or CAX11 / CX33 if CX23 is out
   of stock), the SSH key from step 3, **Backups on**.
5. Hetzner Cloud Firewall, attached to the server:
   - TCP 22 from anywhere (SSH keys only) or from the owner's address.
   - TCP 443 only from Cloudflare's ranges (<https://www.cloudflare.com/ips-v4>,
     <https://www.cloudflare.com/ips-v6>).
   Docker publishes port 443 past the server's own `ufw`, so this outside firewall matters.
6. On the server as root:
   `curl -fsSL https://raw.githubusercontent.com/KosolaVille/nhl-contract-analysis/main/deploy/server-setup.sh | bash`
7. Test NHL access from the server before anything else:
   `curl -sf https://api-web.nhle.com/v1/standings/now | head -c 200`. If it is refused, keep
   ingest on the local machine and copy its results (step 11) instead of the nightly ingest.
8. Cloudflare for the domain:
   - DNS: `A @`, `A www`, `A admin` → server IPv4 (and `AAAA` for IPv6), all **Proxied**.
   - SSL/TLS: mode **Full (strict)**; **Always Use HTTPS** on; minimum TLS 1.2.
   - SSL/TLS → Origin Server: create an **Origin certificate** for `<domain>, *.<domain>`;
     save it as `deploy/certs/origin.pem` and the key as `deploy/certs/origin.key` (mode 600).
   - SSL/TLS → Origin Server → **Authenticated Origin Pulls** (global) on. Save Cloudflare's CA
     from <https://developers.cloudflare.com/ssl/static/authenticated_origin_pull_ca.pem> as
     `deploy/certs/cloudflare-origin-pull-ca.pem`.
   - Rules → Transform Rules → **Modify Request Header**: for all requests, set header
     `X-Origin-Secret` to a random value (`openssl rand -hex 32`). The same value goes to
     `ORIGIN_SECRET` in `.env`. Caddy drops requests without it. This matters because the
     origin-pull certificate is shared by all Cloudflare customers: without the header,
     someone could point their own Cloudflare zone at the server and skip Access.
   - Zero Trust → Access → Applications: self-hosted app for `admin.<domain>`, policy
     *Allow* emails = the owner's address, login method *One-time PIN*.
9. On the server as `deploy`, edit `/opt/nhl/nhl-contract-analysis/.env`: `SITE_DOMAIN`,
   new `POSTGRES_PASSWORD` and `READONLY_DB_PASSWORD` (`openssl rand -base64 32` each),
   `ADMIN_PASSWORD` (16+ characters), `ORIGIN_SECRET` (step 8), `MODEL_SEASON`. Run `deploy/check-env.sh`.
10. First start: `deploy/deploy.sh` (it deploys the tip of `main`).
11. Copy the data once, from the local machine (repository folder):
    ```
    docker compose exec -T db pg_dump -U nhl_owner -d nhl -Fc > nhl.dump
    scp nhl.dump deploy@<server>:/var/backups/nhl/initial.dump
    ```
    then on the server:
    ```
    C="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
    $C exec -T db pg_restore -U nhl_owner -d nhl --clean --if-exists --no-owner < /var/backups/nhl/initial.dump
    $C run --rm migrate
    ```
    `migrate` resets the read-only role's password to the one in `.env`. Check counts
    (players, approved contracts, valued contracts) against the local database.
12. Nothing to set up in GitHub: the server polls the public repository (`nhl-autodeploy.timer`).
13. Free uptime check (e.g. UptimeRobot) on `https://<domain>/` emailing the owner.

## Everyday work

- Change → PR → CI → merge. Within 5 minutes of CI passing on `main`, the server checks out the new tip, builds, runs new
  migrations, smoke-tests the home page and `/api/v1/teams`, and rolls the code back if
  they fail. Logs: `/var/log/nhl/deploy.log`, `journalctl -u nhl-autodeploy`. A commit that failed is skipped until the next one; to retry by hand run `deploy/deploy.sh`.
- Contract review: `https://admin.<domain>` (Access code by email, then the admin password).
- Nightly job: `systemctl list-timers nhl-nightly.timer`, log `/var/log/nhl/nightly.log`.
- Morning job (game forecasts): log `/var/log/nhl/morning.log`. To run it again the same day, delete
  `/opt/nhl/morning-date`.
- Paper bets ([paper-bets.md](paper-bets.md)): log `/var/log/nhl/odds.log`, with the running result after
  every call. To stop them, empty `ODDS_API_KEY` in `.env`.
- Migrations must stay additive: a rollback restores old code, not the old schema.
- Deploys, the nightly job and the morning job share a lock, so they never run at the same time. A deploy can wait
  a few minutes for the morning job.

## Restore a backup

```
C="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
ls -lt /var/backups/nhl/
$C exec -T db pg_restore -U nhl_owner -d nhl --clean --if-exists --no-owner < /var/backups/nhl/<file>.dump
$C run --rm migrate
```
Hetzner's daily server backups (7 kept) cover the case where the whole server is lost.
Test a restore once after launch.

## Security summary

- Public: the React site and the read-only API (GET only, 10 requests/s per visitor with a
  burst of 40, row limits on every list). Security headers and a CSP on every response.
- Private: Postgres (no published port), admin (Cloudflare Access + password), SSH (keys only,
  no root login), `.env` and `deploy/certs/` (on the server only, never in git).
- Licences: non-commercial use only; NHL logos and photos are linked from NHL servers and
  removed on request; MoneyPuck and Wikimedia Commons credited on the site.
