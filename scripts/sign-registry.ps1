param([Parameter(Mandatory)][string]$Source, [Parameter(Mandatory)][ValidatePattern('^[0-9a-f]{64}$')][string]$ReviewedDigest)
$ErrorActionPreference = "Stop"
$review = node scripts/registry.mjs review $Source registry
if ($LASTEXITCODE -or ($review | ConvertFrom-Json).digest -cne $ReviewedDigest) { throw "Review the current release before signing" }
$path = Join-Path $env:LOCALAPPDATA "TestOS/Publisher/registry-1.dpapi"
$key = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($path),$null,'CurrentUser')
try {
    [Convert]::ToBase64String($key) | node scripts/registry.mjs sign $Source registry $ReviewedDigest
    if ($LASTEXITCODE) { throw "Signing failed" }
} finally {
    [Array]::Clear($key)
}
