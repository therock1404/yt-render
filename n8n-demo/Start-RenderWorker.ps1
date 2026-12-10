$ErrorActionPreference = 'Stop'
$bridgeDir = Join-Path $PSScriptRoot 'render-worker'
$pythonExe = (Resolve-Path (Join-Path $PSScriptRoot '..\tools\VideoRemakerStudio\python\python.exe')).Path
try {
    $health = Invoke-RestMethod 'http://127.0.0.1:9280/health' -TimeoutSec 2
    if ($health.service -eq 'youtube-vrs-worker') { Write-Output 'VRS worker is already running'; exit 0 }
    throw 'Port 9280 belongs to another service'
} catch {
    if ($_.Exception.Message -eq 'Port 9280 belongs to another service') { throw }
}
$workerScript = Join-Path $bridgeDir 'server.py'
Start-Process -FilePath $pythonExe -ArgumentList @('-u', ('"' + $workerScript + '"')) -WorkingDirectory $bridgeDir -WindowStyle Hidden -RedirectStandardOutput (Join-Path $bridgeDir 'server.log') -RedirectStandardError (Join-Path $bridgeDir 'server-error.log')
for ($attempt = 0; $attempt -lt 20; $attempt++) {
    Start-Sleep -Milliseconds 500
    try { $health = Invoke-RestMethod 'http://127.0.0.1:9280/health' -TimeoutSec 2; if ($health.service -eq 'youtube-vrs-worker') { Write-Output 'VRS worker ready'; exit 0 } } catch {}
}
throw 'VRS worker did not become ready; inspect render-worker/server-error.log'
