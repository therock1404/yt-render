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
$remotes = & $exe listremotes
if ($LASTEXITCODE) { throw 'Cannot read rclone config' }
if ($remotes -notcontains 'gdrive:') {
    Write-Output 'Connect your Google Drive account in the browser.'
    & $exe config create gdrive drive scope drive | Out-Null
    if ($LASTEXITCODE) { throw 'Google Drive connection failed' }
}
