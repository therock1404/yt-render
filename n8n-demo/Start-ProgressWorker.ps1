$ErrorActionPreference = 'Stop'
$workerDir = Join-Path $PSScriptRoot 'skill-worker'
$pythonExe = (Resolve-Path (Join-Path $PSScriptRoot '..\tools\VideoRemakerStudio\python\python.exe')).Path
try {
    $health = Invoke-RestMethod 'http://127.0.0.1:9282/health' -TimeoutSec 2
    if ($health.service -eq 'youtube-progress-worker') { Write-Output 'Progress worker is already running'; exit 0 }
    throw 'Port 9282 belongs to another service'
} catch {
    if ($_.Exception.Message -eq 'Port 9282 belongs to another service') { throw }
}
$script = Join-Path $workerDir 'progress_server.py'
Start-Process -FilePath $pythonExe -ArgumentList @('-u', ('"' + $script + '"')) -WorkingDirectory $workerDir -WindowStyle Hidden -RedirectStandardOutput (Join-Path $workerDir 'progress-server.log') -RedirectStandardError (Join-Path $workerDir 'progress-server-error.log')
for ($attempt=0; $attempt -lt 20; $attempt++) {
    Start-Sleep -Milliseconds 500
    try { if((Invoke-RestMethod 'http://127.0.0.1:9282/health' -TimeoutSec 2).service -eq 'youtube-progress-worker'){Write-Output 'Progress worker ready'; exit 0} } catch {}
}
throw 'Progress worker did not start; inspect progress-server-error.log'
