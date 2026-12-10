<#
Model runner: after a merge to main, rebuild and run the model on this machine, refresh
the local site, and push a report to the branch model-reports (read by the cloud Claude).

Run by hand:   powershell -ExecutionPolicy Bypass -File tools\model-runner\run.ps1 -Force
Scheduled:     see register.ps1 (every 5 minutes; does nothing unless main has changed).

It never edits code: it only fast-forwards the local main to origin/main. It skips the run
(and logs why, once) if the checkout is not on main, has local changes, Docker is not
running, or main is unchanged.
#>
param(
    [switch]$Force,      # run even if main has not changed since the last run
    [switch]$NoPush,     # write the report locally only
    [string]$Season = "20262027",
    [string[]]$ValueArgs = @()  # extra arguments for nhl-model value, e.g. --d-price-mult 1.4
)

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$State = Join-Path $PSScriptRoot ".state"
$Reports = Join-Path $State "reports"
$LastFile = Join-Path $State "last-run-sha.txt"
$LogFile = Join-Path $State "runner.log"
New-Item -ItemType Directory -Force -Path $Reports | Out-Null

# Log a skip reason only when it changes, so a 5-minute schedule does not flood the log.
function Skip($reason) {
    $file = Join-Path $State "last-skip.txt"
    $prev = if (Test-Path $file) { (Get-Content $file -Raw).Trim() } else { "" }
    if ($prev -ne $reason) { Log "skipping: $reason"; Set-Content -Path $file -Value $reason }
}

function Log($msg) {
    $line = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    Add-Content -Path $LogFile -Value $line
    Write-Host $line
}

# Run a native command, return @{ ok; out }. Stderr is captured with stdout.
function Invoke-Step($title, [string[]]$cmd) {
    Log "step: $title"
    $global:LASTEXITCODE = $null
    # ForEach-Object "$_" turns stderr ErrorRecords into plain lines (PS 5.1).
    $out = [string](& $cmd[0] $cmd[1..($cmd.Length - 1)] 2>&1 | ForEach-Object { "$_" } | Out-String)
    $ok = ($LASTEXITCODE -eq 0)
    if (-not $ok) { Log "step failed: $title (exit $LASTEXITCODE)" }
    return @{ ok = $ok; out = $out; title = $title }
}

Set-Location $Repo

# Only one run at a time.
$Lock = Join-Path $State "run.lock"
if (Test-Path $Lock) {
    $age = (Get-Date) - (Get-Item $Lock).LastWriteTime
    if ($age.TotalMinutes -lt 130) { Log "another run is in progress; skipping"; exit 0 }
    Remove-Item $Lock -Force
}
New-Item -ItemType File -Path $Lock -Force | Out-Null
try {
    & git fetch --quiet origin main 2>&1 | Out-Null
    $remote = (& git rev-parse origin/main).Trim()
    $last = if (Test-Path $LastFile) { (Get-Content $LastFile -Raw).Trim() } else { "" }
    if (-not $Force -and $remote -eq $last) { exit 0 }  # nothing new, stay quiet

    & docker info *> $null
    if ($LASTEXITCODE -ne 0) { Skip "Docker is not running"; exit 0 }
    $branch = (& git rev-parse --abbrev-ref HEAD).Trim()
    if ($branch -ne "main") { Skip "the checkout is on branch $branch, not main"; exit 0 }
    $dirty = & git status --porcelain --untracked-files=no
    if ($dirty) { Skip "the working tree has local changes (commit or stash them)"; exit 0 }
    Remove-Item (Join-Path $State "last-skip.txt") -ErrorAction SilentlyContinue
    & git pull --quiet --ff-only origin main 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { Log "git pull --ff-only failed"; exit 1 }
    $sha = (& git rev-parse --short HEAD).Trim()
    $subject = (& git log -1 --format=%s).Trim()
    Log "running model for main $sha ($subject)"

    $steps = @()
    $steps += Invoke-Step "build images" @("docker", "compose", "build", "migrate", "model", "api", "frontend")
    if ($steps[-1].ok) { $steps += Invoke-Step "migrate" @("docker", "compose", "run", "--rm", "-T", "migrate") }
    if ($steps[-1].ok) { $steps += Invoke-Step "gar" @("docker", "compose", "run", "--rm", "-T", "model", "nhl-model", "gar", "--to-season", $Season) }
    if ($steps[-1].ok) { $steps += Invoke-Step "backtest-impact" @("docker", "compose", "run", "--rm", "-T", "model", "nhl-model", "backtest-impact") }
    if ($steps[-1].ok) {
        $value = @("docker", "compose", "run", "--rm", "-T", "model", "nhl-model", "value", "--season", $Season) + $ValueArgs
        $steps += Invoke-Step "value" $value
    }
    if ($steps[-1].ok) { $steps += Invoke-Step "restart site" @("docker", "compose", "up", "-d", "api", "frontend") }
    $allOk = -not ($steps | Where-Object { -not $_.ok })

    $status = if ($allOk) { "OK" } else { "FAILED at " + ($steps | Where-Object { -not $_.ok } | Select-Object -First 1).title }
    $md = @("# Model run $sha", "", "- Commit: $sha $subject", "- Finished: $(Get-Date -Format 'yyyy-MM-dd HH:mm')", "- Status: $status", "- Value args: $($ValueArgs -join ' ')", "")
    foreach ($s in $steps) {
        $text = $s.out
        # Keep the report short: build output is long and rarely useful.
        if ($s.title -eq "build images" -and $s.ok) { $text = "(built)" }
        elseif ($text.Length -gt 20000) { $text = "...`n" + $text.Substring($text.Length - 20000) }
        $md += "## $($s.title) ($(if ($s.ok) { 'ok' } else { 'FAILED' }))", "", '```', $text.TrimEnd(), '```', ""
    }
    $reportName = "model-run-$sha.md"
    $reportPath = Join-Path $Reports $reportName
    [IO.File]::WriteAllText($reportPath, ($md -join "`n"), (New-Object Text.UTF8Encoding $false))
    Log "report: $reportPath ($status)"

    if (-not $NoPush) {
        # A separate worktree on the branch model-reports, so main is never touched.
        $wt = Join-Path $State "reports-worktree"
        if (-not (Test-Path $wt)) {
            & git worktree prune 2>&1 | Out-Null
            & git ls-remote --exit-code --heads origin model-reports *> $null
            $exists = $LASTEXITCODE
            if ($exists -eq 0) {
                & git fetch --quiet origin model-reports 2>&1 | Out-Null
                & git worktree add --quiet $wt -B model-reports origin/model-reports 2>&1 | Out-Null
            } elseif ($exists -eq 2) {
                & git worktree add --quiet --detach $wt 2>&1 | Out-Null
                if (Test-Path $wt) {
                    Push-Location $wt
                    & git checkout --quiet --orphan model-reports 2>&1 | Out-Null
                    & git rm -rf --quiet . 2>&1 | Out-Null
                    Pop-Location
                }
            } else {
                Log "could not reach origin for model-reports; report kept locally"
            }
        }
        if (Test-Path $wt) {
            Push-Location $wt
            & git pull --quiet --ff-only origin model-reports 2>&1 | Out-Null
            New-Item -ItemType Directory -Force -Path "reports" | Out-Null
            Copy-Item $reportPath (Join-Path "reports" $reportName) -Force
            Copy-Item $reportPath (Join-Path "reports" "latest.md") -Force
            & git add reports 2>&1 | Out-Null
            & git commit --quiet -m "Model run ${sha}: $status" 2>&1 | Out-Null
            & git push --quiet -u origin model-reports 2>&1 | Out-Null
            if ($LASTEXITCODE -ne 0) { Log "push of the report failed" } else { Log "report pushed to model-reports" }
            Pop-Location
        }
    }
    # Record the commit even after a failure, so a broken run is not retried every 5
    # minutes; the next merge or -Force tries again.
    Set-Content -Path $LastFile -Value $remote
    if ($allOk) { exit 0 } else { exit 1 }
}
finally {
    Remove-Item $Lock -Force -ErrorAction SilentlyContinue
    Set-Location $Repo
}
