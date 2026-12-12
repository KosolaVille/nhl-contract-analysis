# 4. Host the public site on one small server behind Cloudflare

Date: 2026-12-12. Status: accepted; live at https://fairpuck.com since 2026-12-12.

## Context

The site (React frontend, FastAPI, Postgres, admin page, nightly ingest and model runs) runs
in Docker Compose on the owner's Windows machine. Going public needs an always-on host,
HTTPS, a domain, and a way to deploy merged PRs without the owner using a command line.
Free tiers were checked in December 2026: free Postgres plans stop at 1 GB and free web
services sleep after 15 minutes, which does not fit play-by-play and shot data.

## Decision

- One Hetzner Cloud server (CX23 or similar, Helsinki) runs the same Compose stack with
  `docker-compose.prod.yml` on top. Cost about 7 EUR a month.
- Cloudflare in front: DNS, HTTPS (Full (strict) with an Origin certificate), caching, DDoS
  protection, and Cloudflare Access (email one-time code) on `admin.<domain>`.
- Only Caddy publishes a port (443). It requires Cloudflare's client certificate
  (Authenticated Origin Pulls) and a secret header that only our zone's request header
  rule adds. The certificate alone is shared by every Cloudflare customer, so the header
  is what keeps others from routing their own Cloudflare zone to the server and skipping
  Access. The Hetzner Cloud Firewall limits port 443 to Cloudflare's addresses.
- The server pulls: every 5 minutes it deploys a new commit on `main` once all GitHub checks
  on it are green (`deploy/auto-deploy.sh` → `deploy/deploy.sh`), with a smoke
  test and automatic rollback of the code.
- The server's database becomes the main copy; the local machine stays for development.
- The site stays non-commercial (NHL terms of service, MoneyPuck terms).

Pull instead of push (decided at launch): GitHub needs no SSH key or secret for the server,
and the repository being public makes unauthenticated polling possible.

## Consequences

- One server to keep patched: unattended security upgrades and monthly image updates.
- Migrations are never rolled back automatically; they must stay additive.
- If NHL's API refuses the server, ingest stays on the local machine and its results are
  copied to the server instead.
