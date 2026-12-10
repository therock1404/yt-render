@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Chua co Python. Dang mo trang tai Python... Nho tick "Add python.exe to PATH" khi cai.
  start https://www.python.org/downloads/windows/
  pause
  exit /b
)
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
echo.
echo Cai xong. Bam dup vao CHAY_TOOL.bat de mo tool.
pause
