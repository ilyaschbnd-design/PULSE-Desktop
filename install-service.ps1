$ErrorActionPreference = "Stop"
$exe = Join-Path $PSScriptRoot "sensor-service\PCCommandCenter.SensorService.exe"
if (-not (Test-Path $exe)) { throw "PULSE sensor service executable not found: $exe" }
$service = "PULSEHardwareSensors"
$existing = Get-Service $service -ErrorAction SilentlyContinue
if ($existing) {
    if ($existing.Status -ne "Stopped") { Stop-Service $service -Force -ErrorAction SilentlyContinue }
    sc.exe delete $service | Out-Null
    Start-Sleep -Seconds 2
}
$bin = '"' + $exe + '"'
sc.exe create $service binPath= $bin start= auto DisplayName= "PULSE Hardware Sensor Service" obj= LocalSystem | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Failed to create PULSE sensor service." }
sc.exe description $service "Collects CPU, GPU, motherboard, storage and fan sensors for PULSE Desktop." | Out-Null
sc.exe failure $service reset= 86400 actions= restart/5000/restart/10000/restart/30000 | Out-Null
Start-Service $service
Start-Sleep -Seconds 3
$health = Invoke-RestMethod "http://127.0.0.1:18085/health" -TimeoutSec 5
if (-not $health.ok) { throw "PULSE sensor service health check failed." }
Write-Host "PULSE sensor service installed and running." -ForegroundColor Green
