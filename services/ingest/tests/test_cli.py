from nhl_ingest.cli import exit_code


def test_partial_run_fails_only_when_strict():
    assert [exit_code(s) for s in ("success", "partial", "failed")] == [0, 0, 1]
    assert [exit_code(s, strict=True) for s in ("success", "partial", "failed")] == [0, 1, 1]
