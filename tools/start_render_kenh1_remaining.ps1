$ErrorActionPreference = 'Stop'
$firstPid = 14192
$python = 'C:\Users\PC\Desktop\Youtube\tools\VideoRemakerStudio\python\python.exe'
$script = 'C:\Users\PC\Desktop\Youtube\tools\render_kenh1_remaining.py'
while (Get-Process -Id $firstPid -ErrorAction SilentlyContinue) { Start-Sleep -Seconds 10 }
Start-Process -FilePath $python -ArgumentList @($script) -WorkingDirectory 'C:\Users\PC\Desktop\Youtube\tools\VideoRemakerStudio' -WindowStyle Hidden
