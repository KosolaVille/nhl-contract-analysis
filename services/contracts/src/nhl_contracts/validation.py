"""Rule-based validation for proposed contract records.

Runs on every proposal (manual or LLM-extracted) before it reaches the approval queue.
Rules return human-readable findings; 'error' blocks approval, 'warning' is highlighted.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal

# Share of the upper limit a single cap hit may take (CBA max player salary).
MAX_CAP_HIT_SHARE = Decimal("0.20")

# Maximum term. The 2026 CBA lowered the limits from 8/7 to 7/6 years
# (re-signing with own team / signing elsewhere).
# Source: https://www.nhl.com/news/nhl-new-collective-bargaining-agreement-details
# The CBA runs from 2026-09-16; verify the exact cut-over date before relying on it.
TERM_RULE_CHANGE = date(2026, 9, 16)
MAX_TERM_OLD = {"own_team": 8, "other_team": 7}
MAX_TERM_NEW = {"own_team": 7, "other_team": 6}


@dataclass(frozen=True)
class ContractProposal:
    player_id: int
    start_season: int
    length_years: int
    cap_hit: Decimal
    signing_status: Literal["ELC", "RFA", "UFA"]
    signing_date: date | None = None
    re_signed_with_own_team: bool | None = None
    signing_team_abbrev: str | None = None
    total_value: Decimal | None = None
    expiry_status: Literal["RFA", "UFA"] | None = None
    has_nmc: bool = False
    has_ntc: bool = False
    clause_notes: str | None = None


@dataclass(frozen=True)
class SeasonCap:
    season_id: int
    upper: Decimal
    league_min_salary: Decimal


@dataclass(frozen=True)
class ExistingContract:
    contract_id: int
    start_season: int
    length_years: int


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: Literal["error", "warning"]
    message: str


@dataclass
class ValidationContext:
    player_exists: bool
    season_cap: SeasonCap | None
    existing_contracts: list[ExistingContract] = field(default_factory=list)


def _years(start_season: int, length: int) -> range:
    first = start_season // 10000
    return range(first, first + length)


def max_term(signing_date: date | None, own_team: bool | None) -> int:
    table = MAX_TERM_NEW if signing_date and signing_date >= TERM_RULE_CHANGE else MAX_TERM_OLD
    return table["other_team"] if own_team is False else table["own_team"]


def validate(p: ContractProposal, ctx: ValidationContext) -> list[Finding]:
    findings: list[Finding] = []

    if not ctx.player_exists:
        findings.append(
            Finding("player_exists", "error", f"player {p.player_id} is not in the NHL registry")
        )

    limit = max_term(p.signing_date, p.re_signed_with_own_team)
    if not 1 <= p.length_years <= limit:
        findings.append(
            Finding("term", "error", f"length {p.length_years} y is outside 1..{limit} y")
        )

    if ctx.season_cap is None:
        findings.append(
            Finding("cap_known", "warning", f"no salary cap figures for season {p.start_season}")
        )
    else:
        cap = ctx.season_cap
        max_hit = cap.upper * MAX_CAP_HIT_SHARE
        if p.cap_hit < cap.league_min_salary:
            findings.append(
                Finding(
                    "cap_hit_min",
                    "error",
                    f"cap hit {p.cap_hit:,} is below the league minimum {cap.league_min_salary:,}",
                )
            )
        if p.cap_hit > max_hit:
            findings.append(
                Finding(
                    "cap_hit_max",
                    "error",
                    f"cap hit {p.cap_hit:,} exceeds the maximum {max_hit:,.0f} (20% of the cap)",
                )
            )

    new_years = set(_years(p.start_season, p.length_years))
    for c in ctx.existing_contracts:
        overlap = new_years & set(_years(c.start_season, c.length_years))
        if overlap:
            findings.append(
                Finding(
                    "no_overlap",
                    "error",
                    f"overlaps contract {c.contract_id} in season(s) starting {sorted(overlap)}",
                )
            )

    if p.signing_status == "ELC" and p.length_years > 3:
        findings.append(Finding("elc_term", "warning", "entry-level contracts are at most 3 years"))

    return findings


def is_approvable(findings: list[Finding]) -> bool:
    return not any(f.severity == "error" for f in findings)
