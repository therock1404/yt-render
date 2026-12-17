@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\produce.ps1" %*
exit /b %errorlevel%
