# ZENKURO — daily Animation Studio run via Windows Task Scheduler.
# Dry-run safe by default: schedules PLAN ONLY (no render/upload) until you
# edit $StudioArgs. Run once in PowerShell (normal user is enough):
#   powershell -ExecutionPolicy Bypass -File bot/install-schedule.ps1
# Remove:  Unregister-ScheduledTask -TaskName "ZENKURO Studio Daily" -Confirm:$false
param(
  [string]$Time = "09:00",
  [string]$StudioArgs = ""   # e.g. "--tts --render" after manual approval flow is trusted
)
$root = Split-Path -Parent $PSScriptRoot
$action = New-ScheduledTaskAction -Execute "node" -Argument "bot/studio.mjs --rank 1 $StudioArgs" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "ZENKURO Studio Daily" -Action $action -Trigger $trigger -Settings $settings -Description "ZENKURO Animation Studio daily plan (dry-run safe; see RUNBOOK.md)" -Force | Out-Null
Write-Output "Installed: 'ZENKURO Studio Daily' at $Time -> node bot/studio.mjs --rank 1 $StudioArgs"
Write-Output "Remove with: Unregister-ScheduledTask -TaskName 'ZENKURO Studio Daily' -Confirm:`$false"
