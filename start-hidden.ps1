$ErrorActionPreference = "Stop"
$exe = Join-Path $PSScriptRoot "PulseCDC.exe"
if (-not (Test-Path $exe)) { throw "PULSE.exe не найден: $exe" }
Start-Process -FilePath $exe -WorkingDirectory $PSScriptRoot
