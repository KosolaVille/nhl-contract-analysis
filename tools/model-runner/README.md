# Model runner

Runs the model on Ville's machine after a merge to `main`, so nobody has to type the run
commands. The flow:

1. The cloud Claude makes a change, the `code-reviewer` agent (Sonnet) reviews it, and the
   PR is opened.
2. Ville merges the PR.
3. Within 5 minutes the scheduled task on Ville's machine sees that `main` changed and
   runs `run.ps1`: pull `main`, rebuild images, `nhl-migrate`, `nhl-model gar`,
   `nhl-model backtest-impact`, `nhl-model value`, restart the API and the React site
   (`api`, `frontend`).
4. The report goes to `tools/model-runner/.state/reports/` and is pushed to the branch
   `model-reports` (`reports/latest.md`), where the cloud Claude reads it.

It never edits code; it only fast-forwards the local `main`. It skips the run if the
checkout is not on `main`, has local changes, Docker is not running, or `main` has not
changed. A failed run is not retried until the next merge (or `run.ps1 -Force`). This works
without any Claude session open. Log: `tools/model-runner/.state/runner.log`.

## Set up once (PowerShell, in the repo folder, no admin rights needed)

    powershell -ExecutionPolicy Bypass -File tools\model-runner\register.ps1

Remove: add `-Remove`. Run by hand now: `run.ps1 -Force`; with extra value arguments:
`run.ps1 -Force -ValueArgs "--d-price-mult","1.4"`.
