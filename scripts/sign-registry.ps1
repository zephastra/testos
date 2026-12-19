param([Parameter(Mandatory)][string]$Source)
$ErrorActionPreference = "Stop"
$path = Join-Path $env:LOCALAPPDATA "TestOS/Publisher/registry-1.dpapi"
$key = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($path),$null,'CurrentUser')
try {
    [Convert]::ToBase64String($key) | node scripts/registry.mjs sign $Source registry
    if ($LASTEXITCODE) { throw "Signing failed" }
} finally {
    [Array]::Clear($key)
}
