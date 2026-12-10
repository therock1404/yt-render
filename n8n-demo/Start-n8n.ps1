$ErrorActionPreference = 'Stop'
$n8nRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\n8n-local')).Path
$env:N8N_USER_FOLDER = Join-Path $PSScriptRoot '..\n8n-data'
$env:N8N_DIAGNOSTICS_ENABLED = 'false'
$env:N8N_PERSONALIZATION_ENABLED = 'false'
& (Join-Path $PSScriptRoot 'Start-Watchdog.ps1')
Set-Location $n8nRoot
& (Join-Path $n8nRoot 'node_modules\.bin\n8n.cmd') start
