from nhl_ingest.cli import exit_code


def test_partial_run_fails_only_when_strict():
    assert [exit_code(s) for s in ("success", "partial", "failed")] == [0, 0, 1]
    assert [exit_code(s, strict=True) for s in ("success", "partial", "failed")] == [0, 1, 1]


def test_a_lineup_failure_does_not_fail_the_nightly_run(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from nhl_ingest import cli

    calls = []

    def broken(settings, season_id):
        calls.append(season_id)
        raise RuntimeError("no boxscores today")

    monkeypatch.setattr(cli, "connect", lambda url: nullcontext())
    monkeypatch.setattr(cli, "run_ingest", lambda *a, **k: SimpleNamespace(status="success"))
    monkeypatch.setattr(cli, "load_lineups", broken)
    assert cli.main(["run", "--season", "20262027"]) == 0
    assert calls == [20262027]
    cli.main(["run", "--teams", "TOR"])  # a partial run leaves the lineups alone
    assert len(calls) == 1
