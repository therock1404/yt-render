@echo off
cd /d "%~dp0"
REM Chay kem cua so CMD de xem loi (dung khi tool khong mo duoc)
"python\python.exe" main.py
echo.
echo Tool da dong. Neu co loi, chup man hinh cua so nay gui ho tro.
pause
