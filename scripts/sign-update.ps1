param([switch]$Initialize,[string]$Folder,[string]$Notes)
$ErrorActionPreference = 'Stop'
$homeDir = Join-Path $env:LOCALAPPDATA 'TestOS\Publisher'
$key = Join-Path $homeDir 'updates-1.dpapi'
Add-Type -AssemblyName System.Security
if ($Initialize -and !(Test-Path -LiteralPath $key)) {
    [IO.Directory]::CreateDirectory($homeDir) | Out-Null
    $seed = [byte[]]::new(32)
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($seed)
    $encrypted = [Security.Cryptography.ProtectedData]::Protect($seed,$null,'CurrentUser')
    $stream = [IO.File]::Open($key,'CreateNew','Write','None')
    try { $stream.Write($encrypted,0,$encrypted.Length) } finally { $stream.Dispose() }
}
$raw = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($key),$null,'CurrentUser')
try {
    [string[]]$options = if ($Initialize) { '--public' } elseif ($Folder -and $Notes) {
        @((Resolve-Path -LiteralPath $Folder).Path,(Resolve-Path -LiteralPath $Notes).Path)
    } else { throw 'Choose -Initialize or provide -Folder and -Notes.' }
    [Convert]::ToBase64String($raw) | & "$PSScriptRoot\..\.venv\Scripts\python.exe" -I "$PSScriptRoot\sign-update.py" @options
    if ($LASTEXITCODE) { throw 'Signing failed' }
} finally { [Array]::Clear($raw,0,$raw.Length) }
