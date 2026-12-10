$ErrorActionPreference = 'Stop'
$workerDir = Join-Path $PSScriptRoot 'skill-worker'
$pythonExe = (Resolve-Path (Join-Path $PSScriptRoot '..\tools\VideoRemakerStudio\python\python.exe')).Path
try {
    $health = Invoke-RestMethod 'http://127.0.0.1:9281/health' -TimeoutSec 2
    if ($health.service -eq 'youtube-skill-worker') { Write-Output 'Production skill worker is already running'; exit 0 }
    throw 'Port 9281 belongs to another service'
} catch {
    if ($_.Exception.Message -eq 'Port 9281 belongs to another service') { throw }
}
$workerScript = Join-Path $workerDir 'server.py'
Start-Process -FilePath $pythonExe -ArgumentList @('-u', ('"' + $workerScript + '"')) -WorkingDirectory $workerDir -WindowStyle Hidden -RedirectStandardOutput (Join-Path $workerDir 'server.log') -RedirectStandardError (Join-Path $workerDir 'server-error.log')
for ($attempt = 0; $attempt -lt 20; $attempt++) {
    Start-Sleep -Milliseconds 500
    try { $health = Invoke-RestMethod 'http://127.0.0.1:9281/health' -TimeoutSec 2; if ($health.service -eq 'youtube-skill-worker') { Write-Output 'Production skill worker ready'; exit 0 } } catch {}
}
throw 'Production skill worker did not start; inspect skill-worker/server-error.log'
