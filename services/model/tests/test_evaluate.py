from nhl_model.evaluate import ValuedRow, evaluate, report, worse_than


def row(name, cat, pos="F", status="UFA", cap=5e6, value=5e6):
    return ValuedRow(name, pos, status, cap, value, value - cap, cat)


EYE = {"A One": "Bargain", "B Two": "Fair", "C Three": "Dead money"}


def test_eye_test_counts_expected_categories_and_missing_players():
    rows = [row("A One", "Bargain"), row("B Two", "Overpay")]
    m = evaluate(rows, EYE)
    assert m["eye_hits"] == 1 and m["eye_total"] == 3
    missing = next(e for e in m["eye"] if e["name"] == "C Three")
    assert missing["actual"] is None and not missing["hit"]


def test_correlation_and_surplus_use_ufa_contracts_of_each_position():
    rows = [
        row("x1", "Fair", cap=1e6, value=2e6),
        row("x2", "Fair", cap=2e6, value=3e6),
        row("x3", "Fair", cap=3e6, value=4e6),
        row("x4", "Fair", status="RFA", cap=9e6, value=0.0),  # ignored
        row("d1", "Bargain", pos="D", cap=1e6, value=3e6),
    ]
    m = evaluate(rows, {})
    assert m["corr_F"] == 1.0
    assert m["mean_ufa_surplus_F"] == 1_000_000
    assert m["corr_D"] is None  # too few
    assert m["categories_F"] == {"Fair": 4} and m["categories_D"] == {"Bargain": 1}


def test_worse_than_flags_eye_test_and_correlation_drops_only():
    prev = {"eye_hits": 8, "eye_total": 16, "corr_F": 0.85, "corr_D": 0.60}
    ok = {"eye_hits": 8, "eye_total": 16, "corr_F": 0.845, "corr_D": 0.70}
    assert worse_than(prev, ok) == []
    bad = worse_than(prev, {"eye_hits": 7, "eye_total": 16, "corr_F": 0.80, "corr_D": 0.60})
    assert len(bad) == 2 and bad[0].startswith("eye test")
    assert worse_than(None, {"eye_hits": 0, "eye_total": 16}) == []


def test_report_mentions_misses_and_comparison():
    now = evaluate([row("A One", "Fair")], EYE)
    text = report(now, {"eye_hits": 1, "eye_total": 3})
    assert "MISS A One" in text and "WORSE" in text


def test_names_match_without_case_accents_or_extra_spaces():
    m = evaluate([row("  alex   OVECHKIN ", "Dead money")], {"Alex Ovechkin": "Dead money"})
    assert m["eye_hits"] == 1
    m = evaluate([row("Tim Stützle", "Bargain")], {"Tim Stutzle": "Bargain"})
    assert m["eye_hits"] == 1


def test_changed_eye_test_list_is_not_counted_as_worse():
    assert worse_than({"eye_hits": 9, "eye_total": 16}, {"eye_hits": 3, "eye_total": 17}) == []


def test_lost_correlation_and_changed_expectations_are_not_hidden():
    def eye(expected_c):
        blank = {"actual": None, "value": None, "cap_hit": None, "hit": False}
        return [
            {"name": "A One", "expected": "Bargain", **blank},
            {"name": "C Three", "expected": expected_c, **blank},
        ]

    prev = {"eye_hits": 2, "eye_total": 2, "eye": eye("Dead money"), "corr_F": 0.8, "corr_D": 0.6}
    # A correlation that can no longer be computed counts as worse.
    gone = {**prev, "corr_D": None}
    assert worse_than(prev, gone) == ["corr_D 0.600 -> none"]
    # Same length, different expectation: hits are not compared, either way.
    changed = {**prev, "eye_hits": 0, "eye": eye("Fair")}
    assert worse_than(prev, changed) == []
    rep = report(
        {
            **changed,
            "categories_F": {},
            "categories_D": {},
            "mean_ufa_surplus_F": None,
            "mean_ufa_surplus_D": None,
        },
        prev,
    )
    assert "expectations have changed" in rep
    # Same expectations: a lost hit is flagged.
    assert worse_than(prev, {**prev, "eye_hits": 1}) == ["eye test 2 -> 1"]


def test_report_lists_the_other_views_eye_hits():
    m = evaluate([row("A One", "Bargain")], EYE, [row("A One", "Bargain")], eye_view="contract")
    assert m["eye_view"] == "contract" and m["eye_hits"] == 1
    m["eye_hits_by_view"] = {"contract": 1, "season": 0}
    text = report(m, None)
    assert "(contract view)" in text and "other views: season 0/3" in text
