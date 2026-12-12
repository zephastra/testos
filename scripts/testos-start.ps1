# Start from this checkout without changing the user's PATH or shell profile.
param([string]$Project = (Split-Path -Parent $PSScriptRoot))
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw 'Install uv first: https://docs.astral.sh/uv/getting-started/installation/'
}
$projectPath = (Resolve-Path -LiteralPath $Project).Path
& uv sync --project $root --all-packages --dev --locked --inexact
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& uv run --project $root --no-sync testos start $projectPath
exit $LASTEXITCODE
