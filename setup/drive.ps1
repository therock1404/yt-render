# Called only when the user chooses Google Drive output.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$tools = Join-Path (Split-Path $PSScriptRoot -Parent) 'tools'
$exe = Get-ChildItem -Path "$tools\rclone-v*-windows-amd64\rclone.exe" -File | Select-Object -First 1 -ExpandProperty FullName
if (-not $exe) {
    $exe = (Get-Command rclone.exe -ErrorAction SilentlyContinue).Source
}
if (-not $exe) {
    $version = 'v1.76.1'
    $name = "rclone-$version-windows-amd64"
    $url = "https://downloads.rclone.org/$version"
    $archive = Join-Path $env:TEMP "$name-$([guid]::NewGuid()).zip"
    try {
        Invoke-WebRequest -UseBasicParsing "$url/$name.zip" -OutFile $archive
        $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash
        $checksums = (Invoke-WebRequest -UseBasicParsing "$url/SHA256SUMS").Content
        if ($checksums -is [byte[]]) { $checksums = [Text.Encoding]::UTF8.GetString($checksums) }
        if ($checksums -notmatch "(?im)^$hash\s+\*?$([regex]::Escape($name))\.zip\s*$") {
            throw 'Rclone SHA-256 mismatch'
        }
        Expand-Archive -LiteralPath $archive -DestinationPath $tools
        $exe = Join-Path $tools "$name\rclone.exe"
    } finally {
        if (Test-Path -LiteralPath $archive) { Remove-Item -LiteralPath $archive }
    }
}
$folder = Join-Path $env:LOCALAPPDATA 'yt-render'
$clientPath = Join-Path (Split-Path $PSScriptRoot -Parent) 'drive-client.json'
if (-not (Test-Path -LiteralPath $clientPath -PathType Leaf)) {
    $clientPath = Join-Path $folder 'drive-client.json'
}
if (-not (Test-Path -LiteralPath $clientPath -PathType Leaf) -and
    (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'drive-client.json.enc') -PathType Leaf)) {
    $python = Join-Path $tools 'VideoRemakerStudio\python\python.exe'
    if (-not (Test-Path -LiteralPath $python)) { throw 'Run setup.ps1 first to install Python.' }
    & $python -c 'import importlib.util, sys; sys.exit(importlib.util.find_spec(sys.argv[1]) is None)' cryptography
    if ($LASTEXITCODE) {
        & $python -m pip install --only-binary=:all: 'cryptography>=44'
        if ($LASTEXITCODE) { throw 'Could not install cryptography for Drive setup.' }
    }
    & $python -X utf8 (Join-Path $PSScriptRoot 'unlock_drive.py')
    if ($LASTEXITCODE) { throw 'Drive client could not be unlocked.' }
}
$options = @()
if (Test-Path -LiteralPath $clientPath -PathType Leaf) {
    try {
        $client = (Get-Content -LiteralPath $clientPath -Raw -Encoding UTF8 | ConvertFrom-Json).installed
    } catch { throw 'Invalid drive-client.json. Download the Google OAuth Desktop app JSON again.' }
    if ($client.client_id -cnotmatch '^[a-zA-Z0-9_-]+\.apps\.googleusercontent\.com$' -or -not $client.client_secret) {
        throw 'Expected Google OAuth Desktop app JSON in drive-client.json'
    }
    # This script runs in its own process. Do not pass the secret in command arguments.
    New-Item -ItemType Directory -Path $folder -Force | Out-Null
    $env:RCLONE_CONFIG_GDRIVE_CLIENT_ID = $client.client_id
    $env:RCLONE_CONFIG_GDRIVE_CLIENT_SECRET = $client.client_secret
    $options = @('--config', (Join-Path $folder ("drive-" + $client.client_id + ".conf")))
    Write-Output 'Using your Google OAuth Desktop client.'
}
$remotes = & $exe listremotes @options
if ($LASTEXITCODE) { throw 'Cannot read rclone config' }
if ($remotes -notcontains 'gdrive:') {
    Write-Output 'Connect your Google Drive account in the browser.'
    & $exe config create gdrive drive scope drive @options | Out-Null
    if ($LASTEXITCODE) { throw 'Google Drive connection failed. For OAuth 403 see CAI-DAT.md.' }
} elseif ($options.Count) {
    # A cancelled first login can leave the remote name without an OAuth token.
    $configPath = $options[1]
    if (-not (Select-String -LiteralPath $configPath -Pattern '^\s*token\s*=\s*\{.*"refresh_token"\s*:\s*"[^"]+"' -Quiet)) {
        & $exe config reconnect gdrive: @options | Out-Null
        if ($LASTEXITCODE) { throw 'Google Drive reconnect failed. See CAI-DAT.md.' }
    }
}
