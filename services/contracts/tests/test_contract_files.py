"""Every agent-collected contract file must parse and pass the rule checks that need no DB."""

import json
from pathlib import Path

import pytest
from nhl_contracts.importer import PROPOSAL_FIELDS
from nhl_contracts.review import proposal_from_json
from nhl_contracts.validation import ValidationContext, validate

DATA = Path(__file__).resolve().parents[3] / "data" / "contracts"
FILES = sorted(DATA.glob("*.json"))


@pytest.mark.parametrize("path", FILES, ids=[p.name for p in FILES])
def test_contract_file_is_valid(path):
    doc = json.loads(path.read_text("utf-8"))
    ctx = ValidationContext(player_exists=True, season_cap=None)
    seen = set()
    for entry in doc["contracts"]:
        assert entry["sources"], f"{entry['player_name']} has no source"
        assert entry["confidence"] in {"high", "medium", "low"}
        publishers = {s["publisher"] for s in entry["sources"]}
        if entry["confidence"] == "high":
            # Two-source rule: high only when two different publishers confirm it.
            assert len(publishers) >= 2, f"{entry['player_name']}: high needs 2 publishers"
        else:
            assert entry.get("confidence_reason"), f"{entry['player_name']}: say why not high"
        p = proposal_from_json({k: v for k, v in entry.items() if k in PROPOSAL_FIELDS})
        errors = [f for f in validate(p, ctx) if f.severity == "error"]
        assert not errors, (entry["player_name"], errors)
        assert p.player_id not in seen, f"duplicate {entry['player_name']}"
        seen.add(p.player_id)
        if p.total_value is not None:
            assert abs(p.total_value - p.cap_hit * p.length_years) <= p.length_years, entry[
                "player_name"
            ]
