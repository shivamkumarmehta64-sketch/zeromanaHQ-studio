# ZENKURO backup — zips config + data + work (excludes node_modules & video renders).
# Usage: powershell -ExecutionPolicy Bypass -File bot/backup.ps1 [-DryRun]
param([switch]$DryRun)
if ($args -contains '--dry-run') { $DryRun = $true }
$root = Split-Path -Parent $PSScriptRoot
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$destDir = Join-Path $root "02-WORK\backups"
$dest = Join-Path $destDir "zenkuro-backup-$stamp.zip"
if ($DryRun) {
  Write-Output "DRY-RUN: would create $dest"
  Write-Output "Contents: data\, bot\*.mjs, bot\*.ps1, bot\*.py, RUNBOOK.md, README.md, ANIMATION-STUDIO.md, index.html, .env.example, n8n\, 01-INPUT\README.md, 03-OUTPUT\README.md"
  Write-Output "(excludes: node_modules, *.mp4 renders, analysis clone, .agents)"
  exit 0
}
New-Item -ItemType Directory -Force -Path $destDir | Out-Null
$stage = Join-Path $env:TEMP "zenkuro-backup-$stamp"
New-Item -ItemType Directory -Force -Path $stage | Out-Null
$items = @("data\roadmap.json","data\performance-ledger.json","data\publish-queue.json","data\rights_manifest.json","data\animation-studio.json","data\stock-pack.json","data\drive-layout.json","data\video-skills-map.json","data\characters\zenkuro-cast.json","RUNBOOK.md","README.md","ANIMATION-STUDIO.md","index.html",".env.example")
foreach ($i in $items) { $s = Join-Path $root $i; if (Test-Path -LiteralPath $s) { $d = Join-Path $stage $i; New-Item -ItemType Directory -Force -Path (Split-Path -Parent $d) | Out-Null; Copy-Item -LiteralPath $s -Destination $d -Force } }
Copy-Item -LiteralPath (Join-Path $root "bot") -Destination $stage -Recurse -Force -Exclude node_modules
Remove-Item -LiteralPath (Join-Path $stage "bot\remotion\node_modules") -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item -LiteralPath (Join-Path $root "n8n") -Destination $stage -Recurse -Force
Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $dest -Force
Remove-Item -LiteralPath $stage -Recurse -Force
$size = [math]::Round((Get-Item -LiteralPath $dest).Length / 1KB, 1)
Write-Output "BACKUP OK: $dest ($size KB)"
