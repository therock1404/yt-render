@echo off
cd /d "%~dp0"
REM Tao bieu tuong "Video Remaker Studio" tren Desktop (tro toi thu muc tool hien tai)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Video Remaker Studio.lnk'));" ^
  "$s.TargetPath='%~dp0python\pythonw.exe'; $s.Arguments='main.py'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0python\pythonw.exe,0'; $s.Save()"
if errorlevel 1 (
    echo [LOI] Khong tao duoc shortcut.
) else (
    echo Da tao bieu tuong "Video Remaker Studio" tren Desktop.
)
pause
