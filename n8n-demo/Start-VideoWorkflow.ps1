$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'Start-Watchdog.ps1')
& (Join-Path $PSScriptRoot 'Start-SkillWorker.ps1')
& (Join-Path $PSScriptRoot 'Start-ProgressWorker.ps1')
try { $n8nReady = (Invoke-RestMethod 'http://127.0.0.1:5678/healthz' -TimeoutSec 2).status -eq 'ok' } catch { $n8nReady = $false }
if (-not $n8nReady) {
    $startScript = Join-Path $PSScriptRoot 'Start-n8n.ps1'
    Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"' + $startScript + '"')) -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $PSScriptRoot 'n8n-start.log') -RedirectStandardError (Join-Path $PSScriptRoot 'n8n-start-error.log')
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        Start-Sleep -Seconds 1
        try { if ((Invoke-RestMethod 'http://127.0.0.1:5678/healthz' -TimeoutSec 2).status -eq 'ok') { $n8nReady = $true; break } } catch {}
    }
}
if (-not $n8nReady) { throw 'n8n did not become ready; inspect n8n-start-error.log' }
Write-Output 'Ready: http://localhost:5678/workflow/EWFBQyzx4OKMoLPu'
