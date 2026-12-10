@echo off
chcp 65001 >nul
cd /d "%~dp0"
pythonw cat_video_hang_loat.py || python cat_video_hang_loat.py
if errorlevel 1 pause