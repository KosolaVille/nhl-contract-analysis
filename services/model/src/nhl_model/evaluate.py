"""Model eval (Ville 2026-12-10): one yardstick for every model change. Pure functions.

A change is accepted only if none of these gets worse than in the last saved eval:
- eye test: how many of Ville's 16 reference contracts get the category he expects
- value vs UFA cap hit correlation, forwards and defencemen
- mean UFA surplus per position is reported too (the market's price level), not gated

Edit EYE_TEST when Ville corrects an expected category.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

# Ville's eye-test list (2026-12-10; Jarvis, Frederic, Wilson and Marchenko updated after
# the miss review of 2026-12-10). Full name -> expected category. The gate scores it
# on EYE_GATE_VIEW (the site's default); the other views are reported beside it.
EYE_TEST: dict[str, str] = {
    "Evan Bouchard": "Bargain",
    "Adam Wilsby": "Good value",
    "Seth Jarvis": "Good value",
    "Jalen Chatfield": "Fair",
    "Mathew Barzal": "Fair",
    "Aleksander Barkov": "Fair",
    "Victor Olofsson": "Fair",
    "Vasily Podkolzin": "Fair",
    "Trent Frederic": "Dead money",
    "Alex Ovechkin": "Dead money",
    "Tom Wilson": "Fair",
    "Zach Whitecloud": "Fair",
    "Drew Doughty": "Overpay",
    "Brayden Point": "Good value",
    "Kirill Marchenko": "Bargain",
    "Kasperi Kapanen": "Fair",
}

# The view whose eye-test hits gate a change: the site's default view.
EYE_GATE_VIEW = "contract"
EYE_REPORT_VIEWS = ("contract", "season", "to_date")

# Correlations may move by this much from run to run without counting as worse.
CORR_TOLERANCE = 0.01


@dataclass(frozen=True)
class ValuedRow:
    name: str
    position_group: str  # "F" or "D"
    signing_status: str
    cap_hit: float
    value: float
    surplus: float
    category: str


def _key(name: str) -> str:
    """Case-, accent- and space-insensitive name key."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return " ".join(plain.casefold().split())


def corr(pairs: list[tuple[float, float]]) -> float | None:
    n = len(pairs)
    if n < 3:
        return None
    mx = sum(x for x, _ in pairs) / n
    my = sum(y for _, y in pairs) / n
    sxy = sum((x - mx) * (y - my) for x, y in pairs)
    sxx = sum((x - mx) ** 2 for x, _ in pairs)
    syy = sum((y - my) ** 2 for _, y in pairs)
    return sxy / (sxx * syy) ** 0.5 if sxx and syy else None


def evaluate(
    rows: list[ValuedRow],
    eye_test: dict[str, str] | None = None,
    eye_rows: list[ValuedRow] | None = None,
    eye_view: str = "season",
) -> dict:
    """Metrics for one valuation run (a JSON-ready dict).

    eye_rows: the rows the eye test is scored on (view `eye_view`), if not `rows`. The
    correlations stay on the projection."""
    eye_test = EYE_TEST if eye_test is None else eye_test
    by_name: dict[str, list[ValuedRow]] = {}
    for r in rows if eye_rows is None else eye_rows:
        by_name.setdefault(_key(r.name), []).append(r)
    eye = []
    for name, expected in eye_test.items():
        found = by_name.get(_key(name), [])
        # Two players with one name: ambiguous, reported as not valued rather than guessed.
        r = found[0] if len(found) == 1 else None
        eye.append(
            {
                "name": name,
                "expected": expected,
                "actual": r.category if r else None,
                "value": round(r.value) if r else None,
                "cap_hit": round(r.cap_hit) if r else None,
                "hit": bool(r and r.category == expected),
            }
        )
    metrics: dict = {
        "eye_view": "projection" if eye_rows is None else eye_view,
        "eye_hits": sum(e["hit"] for e in eye),
        "eye_total": len(eye),
        "eye": eye,
    }
    for pos in ("F", "D"):
        ufa = [r for r in rows if r.position_group == pos and r.signing_status == "UFA"]
        c = corr([(r.value, r.cap_hit) for r in ufa])
        metrics[f"corr_{pos}"] = round(c, 4) if c is not None else None
        metrics[f"mean_ufa_surplus_{pos}"] = (
            round(sum(r.surplus for r in ufa) / len(ufa)) if ufa else None
        )
        counts: dict[str, int] = {}
        for r in rows:
            if r.position_group == pos:
                counts[r.category] = counts.get(r.category, 0) + 1
        metrics[f"categories_{pos}"] = counts
    return metrics


def worse_than(previous: dict | None, now: dict) -> list[str]:
    """What got worse since the previous eval (empty = accepted)."""
    if not previous:
        return []
    out = []
    if comparable_eye(previous, now) and now["eye_hits"] < previous.get("eye_hits", 0):
        out.append(f"eye test {previous['eye_hits']} -> {now['eye_hits']}")
    for pos in ("F", "D"):
        key = f"corr_{pos}"
        a, b = previous.get(key), now.get(key)
        if a is not None and b is None:
            # A correlation that can no longer be computed is not "not worse".
            out.append(f"{key} {a:.3f} -> none")
        elif a is not None and b < a - CORR_TOLERANCE:
            out.append(f"{key} {a:.3f} -> {b:.3f}")
    return out


def _expectations(m: dict) -> dict[str, str] | None:
    eye = m.get("eye")
    return {e["name"]: e["expected"] for e in eye} if eye else None


def comparable_eye(previous: dict, now: dict) -> bool:
    """Eye hits compare only on the same expectations (names and expected categories, not
    just the list length) and the same view (projection or "This season")."""
    same_view = previous.get("eye_view", "projection") == now.get("eye_view", "projection")
    before, after = _expectations(previous), _expectations(now)
    same_list = (
        before == after
        if before is not None and after is not None
        else previous.get("eye_total") == now.get("eye_total")
    )
    return same_view and same_list


def report(now: dict, previous: dict | None) -> str:
    """Plain-text report for the run log."""
    view = now.get("eye_view", "projection")
    lines = [f"-- eval: eye test {now['eye_hits']}/{now['eye_total']} ({view} view)"]
    others = [
        f"{v} {h}/{now['eye_total']}"
        for v, h in (now.get("eye_hits_by_view") or {}).items()
        if v != view
    ]
    if others:
        lines.append("   other views: " + ", ".join(others))
    for e in now["eye"]:
        mark = "ok " if e["hit"] else "MISS"
        value = f"{e['value'] / 1e6:5.2f}M" if e["value"] is not None else "   -  "
        cap = f"{e['cap_hit'] / 1e6:5.2f}M" if e["cap_hit"] is not None else "   -  "
        lines.append(
            f"   {mark} {e['name']:<20} cap {cap} value {value} "
            f"{e['actual'] or 'not valued':<11} expected {e['expected']}"
        )
    for pos in ("F", "D"):
        c = now.get(f"corr_{pos}")
        b = now.get(f"mean_ufa_surplus_{pos}")
        lines.append(
            f"   {pos}: value vs UFA cap hit corr {'-' if c is None else f'{c:.3f}'}, "
            f"mean UFA surplus {'-' if b is None else f'{b / 1e6:+.2f}M'}, "
            + ", ".join(f"{k} {n}" for k, n in sorted(now[f"categories_{pos}"].items()))
        )
    if previous:
        bad = worse_than(previous, now)
        p_eye = f"{previous.get('eye_hits')}/{previous.get('eye_total')}"
        if previous.get("eye_view", "projection") != now.get("eye_view", "projection"):
            p_eye += f" on the {previous.get('eye_view', 'projection')} view, not compared"
        elif not comparable_eye(previous, now):
            p_eye += ", the eye-test expectations have changed since, not compared"
        lines.append(
            "   vs baseline eval: "
            + (("WORSE: " + "; ".join(bad)) if bad else f"not worse (eye test was {p_eye})")
        )
    else:
        lines.append("   vs baseline eval: none saved yet")
    return "\n".join(lines)
