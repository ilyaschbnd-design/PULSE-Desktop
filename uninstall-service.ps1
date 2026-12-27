$service = "PULSEHardwareSensors"
$s = Get-Service $service -ErrorAction SilentlyContinue
if ($s) {
    if ($s.Status -ne "Stopped") { Stop-Service $service -Force -ErrorAction SilentlyContinue }
    sc.exe delete $service | Out-Null
    Write-Host "PULSE sensor service removed." -ForegroundColor Green
} else {
    Write-Host "PULSE sensor service is not installed."
}
