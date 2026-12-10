$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repoRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run uv sync --all-packages --dev first.' }
Push-Location $repoRoot
try {
    & $python scripts/initialize_local.py
    if ($LASTEXITCODE -ne 0) { throw 'Database initialization failed.' }
    if (-not (Get-ChildItem work/tools/k6 -Filter k6.exe -Recurse -ErrorAction SilentlyContinue)) {
        throw 'Place the official k6 Windows executable under work/tools/k6 first.'
    }
    $services = @(@('api',8000), @('target',9001), @('worker',0), @('web',3001))
    foreach ($service in $services) {
        $name = $service[0]
        $port = $service[1]
        $existing = if ($port) {
            Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
        } else {
            Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
                Where-Object CommandLine -Match 'scripts[/\\]local_service.py worker'
        }
        if (-not $existing) {
            Start-Process -FilePath $python -ArgumentList @('scripts/local_service.py',$name) `
                -WorkingDirectory $repoRoot -WindowStyle Hidden `
                -RedirectStandardOutput (Join-Path $repoRoot "work/$name.stdout.log") `
                -RedirectStandardError (Join-Path $repoRoot "work/$name.stderr.log") | Out-Null
        }
    }
    Write-Output 'TestOS: http://127.0.0.1:3001'
    Write-Output 'Login details: work/local-access.txt. Service logs: work/*.log'
} finally { Pop-Location }
