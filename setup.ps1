# Cai dat sau khi clone. Chay lai duoc nhieu lan: phan da co se duoc bo qua.
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1
# -SkipModel: khong tai model Whisper (~1.6 GB), se tai khi dung lan dau.
param([switch]$SkipModel)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$root = $PSScriptRoot
$studio = Join-Path $root 'tools\VideoRemakerStudio'
# Ma nguon Studio nam o goc repo; worker goi qua tools\VideoRemakerStudio (junction).
if (-not (Test-Path $studio)) {
    New-Item -ItemType Junction -Path $studio -Target (Join-Path $root 'VideoRemakerStudio') | Out-Null
}
$studioConfig = Join-Path $studio 'config.json'
if (-not (Test-Path $studioConfig)) { Copy-Item (Join-Path $root 'setup\studio-config.default.json') $studioConfig }
$tmp = Join-Path $env:TEMP 'youtube-setup'
New-Item -ItemType Directory -Force $tmp | Out-Null

function Invoke-Checked($exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "Loi ($LASTEXITCODE): $exe $arguments" }
}

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw 'Chua co Node.js. Cai: winget install OpenJS.NodeJS.LTS (can ban 24), roi mo lai PowerShell.'
}

Write-Output '[1/6] n8n (npm ci)'
$n8n = Join-Path $root 'n8n-local\node_modules\.bin\n8n.cmd'
if (-not (Test-Path $n8n)) {
    Push-Location (Join-Path $root 'n8n-local')
    try { Invoke-Checked 'npm.cmd' @('ci', '--no-audit', '--no-fund') } finally { Pop-Location }
}

Write-Output '[2/6] Python 3.11.9 rieng cho tool'
$python = Join-Path $studio 'python\python.exe'
if (-not (Test-Path $python)) {
    $zip = Join-Path $tmp 'python.zip'
    Invoke-WebRequest 'https://www.nuget.org/api/v2/package/python/3.11.9' -OutFile $zip
    Expand-Archive $zip (Join-Path $tmp 'python') -Force
    Copy-Item (Join-Path $tmp 'python\tools') (Join-Path $studio 'python') -Recurse
    Invoke-Checked $python @('-m', 'ensurepip', '--upgrade')
}
Invoke-Checked $python @('-m', 'pip', 'install', '-q', '-r', (Join-Path $root 'setup\requirements-studio.txt'))

Write-Output '[3/6] yt-dlp va piper (venv)'
$venvs = @(
    @{ Path = 'tools\yt-dlp-meta-venv'; Req = 'setup\requirements-ytdlp.txt' },
    @{ Path = 'tools\piper-runtime\.venv'; Req = 'setup\requirements-piper.txt' }
)
foreach ($v in $venvs) {
    $dir = Join-Path $root $v.Path
    $py = Join-Path $dir 'Scripts\python.exe'
    if (-not (Test-Path $py)) { Invoke-Checked $python @('-m', 'venv', $dir) }
    Invoke-Checked $py @('-m', 'pip', 'install', '-q', '-r', (Join-Path $root $v.Req))
}
$voices = Join-Path $root 'tools\piper-runtime\voices'
if (-not (Test-Path (Join-Path $voices 'vi_VN-vais1000-medium.onnx'))) {
    New-Item -ItemType Directory -Force $voices | Out-Null
    Invoke-Checked (Join-Path $root 'tools\piper-runtime\.venv\Scripts\python.exe') @('-m', 'piper.download_voices', 'vi_VN-vais1000-medium', '--data-dir', $voices)
}

Write-Output '[4/6] FFmpeg'
if (-not (Test-Path (Join-Path $studio 'ffmpeg.exe'))) {
    $zip = Join-Path $tmp 'ffmpeg.zip'
    Invoke-WebRequest 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile $zip
    Expand-Archive $zip (Join-Path $tmp 'ffmpeg') -Force
    $bin = (Get-ChildItem (Join-Path $tmp 'ffmpeg') -Recurse -Filter ffmpeg.exe | Select-Object -First 1).DirectoryName
    Copy-Item (Join-Path $bin 'ffmpeg.exe'), (Join-Path $bin 'ffprobe.exe') $studio
    $cut = Get-ChildItem (Join-Path $root 'tools') -Directory -Filter 'C*t Video' | Select-Object -First 1
    if ($cut) { Copy-Item (Join-Path $bin '*.exe') $cut.FullName }
}

Write-Output '[5/6] Model Whisper large-v3-turbo'
if (-not $SkipModel) {
    Invoke-Checked $python @('-c', 'import sys; from faster_whisper import download_model; download_model(''large-v3-turbo'', cache_dir=sys.argv[1])', (Join-Path $studio 'models'))
}

Write-Output '[6/6] Du lieu n8n: workflow + Data Table rong'
$ai = Join-Path $root 'n8n-demo\skill-worker\ai_providers.json'
if (-not (Test-Path $ai)) { Copy-Item (Join-Path $root 'n8n-demo\skill-worker\ai_providers.example.json') $ai }
$data = Join-Path $root 'n8n-data'
if (Test-Path (Join-Path $data '.n8n\database.sqlite')) {
    Write-Output 'Da co database n8n - giu nguyen, khong nhap lai.'
} else {
    $env:N8N_USER_FOLDER = $data
    $env:N8N_DIAGNOSTICS_ENABLED = 'false'
    Invoke-Checked $n8n @('import:workflow', '--separate', "--input=$(Join-Path $root 'setup\workflows')")
    Invoke-Checked $python @((Join-Path $root 'setup\seed_data_tables.py'), (Join-Path $data '.n8n\database.sqlite'))
    foreach ($id in Get-Content (Join-Path $root 'setup\active-workflows.txt')) {
        if ($id) { Invoke-Checked $n8n @('publish:workflow', "--id=$id") }
    }
}
Write-Output 'Xong. Chay: .\n8n-demo\Start-VideoWorkflow.ps1'
