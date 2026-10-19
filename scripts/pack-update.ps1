# Pack latest commit (HEAD) into update.zip at repo root.
# Usage: .\scripts\pack-update.ps1
# Then copy update.zip to the host and run: sh scripts/apply-update.sh

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Error "git not found in PATH"
}

$Status = @(git status --porcelain)
if ($Status.Count -gt 0) {
    Write-Warning "Uncommitted changes - zip will contain only HEAD commit:"
    $Status | ForEach-Object { Write-Host "  $_" }
}

$Out = Join-Path $Root "update.zip"
if (Test-Path $Out) {
    Remove-Item -Force $Out
}

git archive --format=zip -o $Out HEAD
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

$Commit = git rev-parse --short HEAD
$Msg = git log -1 --pretty=%s
$SizeKb = [math]::Round((Get-Item $Out).Length / 1KB, 1)
Write-Host "OK: $Out"
Write-Host "    commit $Commit - $Msg"
Write-Host "    size   $SizeKb KB"
