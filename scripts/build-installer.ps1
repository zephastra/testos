param([Parameter(Mandatory)][string]$Folder)
$ErrorActionPreference = "Stop"
$path = (Resolve-Path -LiteralPath $Folder).Path
$name = Split-Path $path -Leaf
if ($name -notmatch '^TestOS-Local-[0-9]+$') { throw "Expected packaged desktop" }
$base = Join-Path (Split-Path $path) ($name.Replace('Local','Setup'))
$required = @('TestOS.exe','modules','runtime','resources')
$helpers = @('bridge.py','cloud.py','local_models.py','node-catalog.json','testos_cli.agent_hook.py')
foreach ($item in $helpers) {
    if (!(Test-Path -LiteralPath (Join-Path $path "resources/$item") -PathType Leaf)) {throw "Missing $item"}
}
foreach ($item in Get-ChildItem -LiteralPath (Join-Path $path 'resources') -Force) {
    if ($item.Name -notin $helpers) {throw "Unexpected internal file $item"}
}
$required += @('version.txt','testos.cmd','TestOS-Connect.cmd','TestOS-Review.cmd','LICENSE','START-HERE.md')
$allowed = $required
foreach ($file in Get-ChildItem -LiteralPath $path -Force) {
    if ($file.Name -notin $allowed) {throw "Unexpected file in package $file"}
}
foreach ($file in $required) {
    if (!(Test-Path -LiteralPath (Join-Path $path $file))) { throw "Missing $file" }
}
foreach ($item in Get-ChildItem -LiteralPath $path -Recurse -Force) {
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $item.Extension -in @('.dmp','.log','.db')) {
        throw "Unexpected state or link in package $item"
    }
}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$csc = "$env:SystemRoot\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$src = "$base.cs"
$icon = (Resolve-Path -LiteralPath "$PSScriptRoot/../apps/desktop/src-tauri/icons/icon.ico").Path
$opts = @('/nologo','/target:winexe','/platform:x64','/r:System.IO.Compression.dll',
    '/r:System.IO.Compression.FileSystem.dll','/r:System.Windows.Forms.dll','/r:Microsoft.CSharp.dll',
    "/win32icon:$icon")
$installer = "$base.exe"
(Get-Content "$PSScriptRoot/DesktopSetup.cs" -Raw -Encoding UTF8).Replace("BUILD_ID",$name) | Set-Content $src -Encoding utf8BOM
$launcher = Join-Path $PSScriptRoot 'DesktopLauncher.cs'
& $csc /nologo /target:exe /platform:x64 /r:Microsoft.CSharp.dll "/win32icon:$icon" "/out:$base.mcp.exe" $launcher
if ($LASTEXITCODE) { throw "MCP launcher build failed" }
$opts += "/resource:$base.mcp.exe,connector"
& $csc @opts /define:MANAGER "/out:$base.manager.exe" $src
if ($LASTEXITCODE) { throw "Maintenance utility build failed" }
$archive = "$base-$([guid]::NewGuid().ToString('N')).zip"
[IO.Compression.ZipFile]::CreateFromDirectory($path,$archive)
& $csc @opts "/resource:$archive,package" "/resource:$base.manager.exe,manager" "/out:$installer" $src
if ($LASTEXITCODE) { throw "Setup build failed" }
[IO.File]::Delete($archive)
$test = Start-Process -FilePath $installer -ArgumentList '--verify' -Wait -WindowStyle Hidden -PassThru -RedirectStandardError "$base.verify.log"
if ($test.ExitCode) { throw "Installer verification failed $($test.ExitCode). See $base.verify.log" }
Write-Output "Install, rollback, uninstall and data retention verified in isolation. $installer"
