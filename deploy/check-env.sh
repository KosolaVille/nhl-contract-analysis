#!/usr/bin/env bash
# Refuses to deploy with missing or example secrets. Run from the repository root.
#   deploy/check-env.sh [path/to/.env]
set -euo pipefail
ENV_FILE=${1:-.env}
fail=0
err() { echo "check-env: $*" >&2; fail=1; }

[ -f "$ENV_FILE" ] || { echo "check-env: $ENV_FILE not found (copy .env.example and fill it in)" >&2; exit 1; }

# The value of KEY as written in the file (last assignment wins), without quotes.
get() { grep -E "^$1=" "$ENV_FILE" | tail -n1 | cut -d= -f2- | sed -e 's/^["'\'']//' -e 's/["'\'']$//' || true; }

if grep -qiE '^[A-Z_]+=.*change-me' "$ENV_FILE"; then
  err "replace every 'change-me' example value in $ENV_FILE"
fi
for key in POSTGRES_PASSWORD READONLY_DB_PASSWORD; do
  v=$(get "$key")
  [ ${#v} -ge 24 ] || err "$key must be at least 24 characters (openssl rand -base64 32)"
done
v=$(get ADMIN_PASSWORD)
[ ${#v} -ge 16 ] || err "ADMIN_PASSWORD must be at least 16 characters"
v=$(get ORIGIN_SECRET)
[ ${#v} -ge 32 ] || err "ORIGIN_SECRET must be at least 32 characters (openssl rand -hex 32), the same value as in Cloudflare's request header rule"
[ -n "$(get SITE_DOMAIN)" ] || err "SITE_DOMAIN is empty (the public domain, e.g. example.com)"

for f in origin.pem origin.key cloudflare-origin-pull-ca.pem; do
  [ -s "deploy/certs/$f" ] || err "deploy/certs/$f is missing (see docs/deploy.md)"
done

[ "$fail" -eq 0 ] && echo "check-env: ok"
exit "$fail"
