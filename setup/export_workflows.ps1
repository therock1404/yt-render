# Chay truoc khi commit neu da sua workflow trong n8n: xuat ra setup\workflows, bo credentials va thong tin chu so huu.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$env:N8N_USER_FOLDER = Join-Path $root 'n8n-data'
$env:N8N_DIAGNOSTICS_ENABLED = 'false'
$out = Join-Path $env:TEMP "n8n-export-$PID"
Push-Location (Join-Path $root 'n8n-local')
try { & .\node_modules\.bin\n8n.cmd export:workflow --all --separate --pretty "--output=$out" } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { throw 'Export that bai' }
& (Join-Path $root 'tools\VideoRemakerStudio\python\python.exe') (Join-Path $PSScriptRoot 'sanitize_export.py') $out (Join-Path $env:N8N_USER_FOLDER '.n8n\database.sqlite')
if ($LASTEXITCODE -ne 0) { throw 'Lam sach that bai' }
Remove-Item $out -Recurse -Force
