@echo off
cd /d "%~dp0"
if not exist "python\pythonw.exe" (
    echo [LOI] Thieu thu muc "python" - hay giai nen / chep lai DAY DU thu muc tool.
    pause
    exit /b 1
)
REM Chay khong hien cua so CMD
start "" "python\pythonw.exe" main.py
exit /b 0
