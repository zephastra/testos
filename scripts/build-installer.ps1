param([Parameter(Mandatory)][string]$Folder)
$ErrorActionPreference = "Stop"
$path = (Resolve-Path -LiteralPath $Folder).Path
$name = Split-Path $path -Leaf
if ($name -notmatch '^TestOS-Local-[0-9]+$') { throw "Expected packaged desktop" }
$base = Join-Path (Split-Path $path) ($name.Replace('Local','Setup'))
foreach ($file in Get-ChildItem -LiteralPath $path -Force) {
    if ($file.Name -notin @('TestOS.exe','modules','runtime','bridge.py','cloud.py','local_models.py','example','project-example','mutation-example')) {throw "Unexpected file in package $file"}
}
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory($path,"$base.zip")
(Get-Content "$PSScriptRoot/DesktopSetup.cs" -Raw).Replace("BUILD_ID",$name) | Set-Content "$base.cs" -Encoding utf8BOM
& "$env:SystemRoot/Microsoft.NET/Framework64/v4.0.30319/csc.exe" /nologo /target:winexe /platform:x64 /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll /r:System.Windows.Forms.dll /r:Microsoft.CSharp.dll "/resource:$base.zip,package" "/out:$base.exe" "$base.cs"
if ($LASTEXITCODE) { throw "Setup build failed" }
$test = Start-Process -FilePath "$base.exe" -ArgumentList '--verify' -Wait -WindowStyle Hidden -PassThru
if ($test.ExitCode) {throw "Installer verification failed $($test.ExitCode)"}
Write-Output "Install + upgrade + rollback shortcut verified $base.exe"