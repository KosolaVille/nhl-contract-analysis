#!/usr/bin/env bash
# Pull-based deploy, run every 5 minutes by the nhl-autodeploy timer: when main has a new
# commit and every GitHub check on it has passed, run deploy/deploy.sh.
# The server only reads the public repository, so no deploy key or GitHub secret is needed.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=${REPO:-KosolaVille/nhl-contract-analysis}
STATE_FILE=${STATE_FILE:-/opt/nhl/deployed-sha}
FAILED_FILE=${FAILED_FILE:-/opt/nhl/failed-sha}

# The morning forecasts share this timer. A failure there must not stop deploys.
deploy/morning.sh || echo "auto-deploy: the morning job failed, see morning.log" >&2
# Odds for the paper bets, five times a day. The same goes for this.
deploy/odds.sh || echo "auto-deploy: the odds job failed, see odds.log" >&2

git fetch --quiet origin main
HEAD_SHA=$(git rev-parse origin/main)
[ "$HEAD_SHA" = "$(cat "$STATE_FILE" 2>/dev/null || true)" ] && exit 0
# A commit that already failed to deploy is not retried; the next commit is.
[ "$HEAD_SHA" = "$(cat "$FAILED_FILE" 2>/dev/null || true)" ] && exit 0

# CI must be finished and green on that commit. Unauthenticated API: 60 requests/hour,
# this uses 12.
status=$(curl -fsS -H "Accept: application/vnd.github+json" \
  "https://api.github.com/repos/$REPO/commits/$HEAD_SHA/check-runs?per_page=100" \
  | python3 -c '
import json, sys
runs = json.load(sys.stdin)["check_runs"]
if not runs:
    print("pending")
elif any(r["status"] != "completed" for r in runs):
    print("pending")
elif all(r["conclusion"] in ("success", "skipped", "neutral") for r in runs):
    print("green")
else:
    print("red")
')

case "$status" in
  green)
    if ! deploy/deploy.sh; then
      echo "$HEAD_SHA" > "$FAILED_FILE"
      exit 1
    fi
    ;;
  pending) exit 0 ;;
  *) echo "auto-deploy: CI is not green on ${HEAD_SHA:0:7}; not deploying" >&2; exit 0 ;;
esac
