$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$studio = Join-Path $root 'tools\VideoRemakerStudio'
$python = Join-Path $studio 'python\python.exe'
$required = @(
    $python
    (Join-Path $studio 'ffmpeg.exe')
    (Join-Path $studio 'ffprobe.exe')
    (Join-Path $root 'tools\yt-dlp-meta-venv\Scripts\yt-dlp.exe')
    (Join-Path $root 'tools\deno\deno.exe')
    (Join-Path $root 'tools\yt-dlp-meta-venv\Lib\site-packages\pytubefix\__init__.py')
    (Join-Path $root 'n8n-demo\skill-worker\ai_providers.json')
)
if ($required | Where-Object { -not (Test-Path -LiteralPath $_ -PathType Leaf) }) {
    & (Join-Path $root 'setup.ps1')
}
& (Join-Path $root 'n8n-demo\Start-Watchdog.ps1')
if ($LASTEXITCODE -ne 0) { throw 'Watchdog could not start' }
& $python -X utf8 -u (Join-Path $root 'n8n-demo\skill-worker\produce_cli.py') @args
exit $LASTEXITCODE
