$ErrorActionPreference = "Stop"
$exe = Join-Path $PSScriptRoot "PULSE.exe"
if (-not (Test-Path $exe)) { throw "PULSE.exe не найден: $exe" }
Start-Process -FilePath $exe -WorkingDirectory $PSScriptRoot
