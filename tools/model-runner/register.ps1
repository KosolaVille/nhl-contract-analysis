<#
Registers the model runner as a scheduled task for the current user (no admin rights):
every 5 minutes it checks whether main has changed and, if so, runs run.ps1.

    powershell -ExecutionPolicy Bypass -File tools\model-runner\register.ps1
Remove it:
    powershell -ExecutionPolicy Bypass -File tools\model-runner\register.ps1 -Remove
#>
param([switch]$Remove, [int]$EveryMinutes = 5)

$Name = "nhl-model-runner"
if ($Remove) {
    Unregister-ScheduledTask -TaskName $Name -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed scheduled task $Name"
    exit 0
}
$Script = (Resolve-Path (Join-Path $PSScriptRoot "run.ps1")).Path
$Action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Script`""
$Trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes $EveryMinutes) -RepetitionDuration (New-TimeSpan -Days 3650)
$Settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2)
Register-ScheduledTask -TaskName $Name -Action $Action -Trigger $Trigger -Settings $Settings `
    -Description "Runs the NHL contract model after main changes (tools/model-runner)" -Force | Out-Null
Write-Host "Registered ${Name}: checks main every $EveryMinutes minutes."
Write-Host "Log: $(Join-Path $PSScriptRoot '.state\runner.log')"
