"""Check a collected contract file: uv run python tools/contract-collection/check.py data/contracts/<TEAM>_20262027.json

EXT_<season>.json holds signed extensions from every team: each must start in that season, and
the file need not cover any roster."""

import json
import sys
from pathlib import Path

from nhl_contracts.importer import PROPOSAL_FIELDS
from nhl_contracts.review import proposal_from_json
from nhl_contracts.validation import ValidationContext, validate

BANNED = ("puckpedia", "capwages", "spotrac", "capfriendly")
path = Path(sys.argv[1])
doc = json.loads(path.read_text("utf-8"))
team = doc["team"]
extensions = team == "EXT"
rosters = Path(__file__).parent / "rosters"
roster = {
    int(line.split("|")[0]): line.split("|")[1]
    for path_ in (sorted(rosters.glob("*.txt")) if extensions else [rosters / f"{team}.txt"])
    for line in path_.read_text("utf-8").splitlines()
    if line
}
problems, seen = [], set()
for e in doc["contracts"]:
    n = e.get("player_name")
    try:
        p = proposal_from_json({k: v for k, v in e.items() if k in PROPOSAL_FIELDS})
    except Exception as exc:
        problems.append(f"{n}: does not parse: {exc}")
        continue
    if p.player_id not in roster:
        problems.append(f"{n}: player_id {p.player_id} not on {team} roster")
    if p.player_id in seen:
        problems.append(f"{n}: duplicate")
    seen.add(p.player_id)
    if extensions:
        if p.start_season != doc["season_id"]:
            problems.append(f"{n}: extension does not start in {doc['season_id']}")
    elif not (p.start_season // 10000 <= 2026 < p.start_season // 10000 + p.length_years):
        problems.append(f"{n}: contract does not cover 2026-27")
    for f in validate(p, ValidationContext(player_exists=True, season_cap=None)):
        if f.severity == "error":
            problems.append(f"{n}: {f.message}")
    srcs = e.get("sources") or []
    if not srcs:
        problems.append(f"{n}: no sources")
    if any(b in (s.get("url") or "").lower() for s in srcs for b in BANNED):
        problems.append(f"{n}: banned source")
    pubs = {s.get("publisher") for s in srcs}
    if e.get("confidence") == "high" and len(pubs) < 2:
        problems.append(f"{n}: high needs 2 publishers")
    if e.get("confidence") != "high" and not e.get("confidence_reason"):
        problems.append(f"{n}: missing confidence_reason")
    if (
        p.total_value is not None
        and abs(p.total_value - p.cap_hit * p.length_years) > p.length_years
    ):
        problems.append(f"{n}: total_value != cap_hit*length")
covered = seen | {u.get("player_id") for u in doc.get("unresolved", [])}
for pid, name in roster.items():
    if not extensions and pid not in covered:
        problems.append(f"{name}: missing (add contract or unresolved)")
print(
    "\n".join(problems)
    if problems
    else f"OK {team}: {len(doc['contracts'])} contracts, {len(doc.get('unresolved', []))} unresolved"
)
