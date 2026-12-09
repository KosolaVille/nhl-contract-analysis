from datetime import date
from decimal import Decimal

from nhl_contracts.validation import (
    ContractProposal,
    ExistingContract,
    SeasonCap,
    ValidationContext,
    is_approvable,
    max_term,
    validate,
)

CAP_2627 = SeasonCap(20262027, Decimal("104000000"), Decimal("850000"))


def proposal(**kw) -> ContractProposal:
    base = dict(
        player_id=8479318,
        start_season=20262027,
        length_years=4,
        cap_hit=Decimal("5500000"),
        signing_status="UFA",
        signing_date=date(2026, 10, 1),
        re_signed_with_own_team=True,
    )
    base.update(kw)
    return ContractProposal(**base)


def ctx(**kw) -> ValidationContext:
    base = dict(player_exists=True, season_cap=CAP_2627, existing_contracts=[])
    base.update(kw)
    return ValidationContext(**base)


def rules(findings):
    return {f.rule for f in findings}


def test_valid_contract_passes():
    findings = validate(proposal(), ctx())
    assert findings == []
    assert is_approvable(findings)


def test_unknown_player_is_error():
    assert "player_exists" in rules(validate(proposal(), ctx(player_exists=False)))


def test_cap_hit_below_league_minimum():
    f = validate(proposal(cap_hit=Decimal("800000")), ctx())
    assert "cap_hit_min" in rules(f)
    assert not is_approvable(f)


def test_cap_hit_above_twenty_percent():
    assert "cap_hit_max" in rules(validate(proposal(cap_hit=Decimal("21000000")), ctx()))


def test_term_limits_change_with_new_cba():
    assert max_term(date(2025, 7, 1), True) == 8
    assert max_term(date(2025, 7, 1), False) == 7
    assert max_term(date(2026, 10, 1), True) == 7
    assert max_term(date(2026, 10, 1), False) == 6
    assert "term" in rules(validate(proposal(length_years=8), ctx()))


def test_overlapping_contract_is_error():
    existing = [ExistingContract(contract_id=1, start_season=20242025, length_years=3)]
    f = validate(proposal(start_season=20262027), ctx(existing_contracts=existing))
    assert "no_overlap" in rules(f)


def test_extension_starting_after_current_deal_is_fine():
    existing = [ExistingContract(contract_id=1, start_season=20232024, length_years=3)]
    assert validate(proposal(start_season=20262027), ctx(existing_contracts=existing)) == []


def test_missing_cap_figures_is_only_a_warning():
    f = validate(proposal(), ctx(season_cap=None))
    assert rules(f) == {"cap_known"}
    assert is_approvable(f)
