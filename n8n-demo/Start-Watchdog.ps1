$ErrorActionPreference = 'Stop'
# The watchdog (port 9280) starts and restarts the skill worker (9281) and the progress/queue worker (9282).
$workerDir = Join-Path $PSScriptRoot 'skill-worker'
$pythonExe = (Resolve-Path (Join-Path $PSScriptRoot '..\tools\VideoRemakerStudio\python\python.exe')).Path
function Test-Watchdog {
    try { return (Invoke-RestMethod 'http://127.0.0.1:9280/health' -TimeoutSec 2).service -eq 'youtube-watchdog' } catch { return $false }
}
if (Test-Watchdog) { Write-Output 'Watchdog is already running'; exit 0 }
$script = Join-Path $workerDir 'watchdog.py'
Start-Process -FilePath $pythonExe -ArgumentList @('-u', ('"' + $script + '"')) -WorkingDirectory $workerDir -WindowStyle Hidden -RedirectStandardOutput (Join-Path $workerDir 'watchdog.log') -RedirectStandardError (Join-Path $workerDir 'watchdog-error.log')
for ($attempt = 0; $attempt -lt 20; $attempt++) {
    Start-Sleep -Milliseconds 500
    if (Test-Watchdog) { Write-Output 'Watchdog ready'; exit 0 }
}
throw 'Watchdog did not start; inspect skill-worker/watchdog-error.log'
