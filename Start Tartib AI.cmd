@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -X utf8 bot.py --token-dialog
    if errorlevel 1 pause
    exit /b
)
if exist "%LocalAppData%\Python\pythoncore-3.14-64\python.exe" (
    "%LocalAppData%\Python\pythoncore-3.14-64\python.exe" -X utf8 bot.py --token-dialog
    if errorlevel 1 pause
    exit /b
)
py -3 -c "import sqlite3" >nul 2>&1
if not errorlevel 1 (
    py -3 -X utf8 bot.py --token-dialog
    if errorlevel 1 pause
    exit /b
)
python -c "import sqlite3" >nul 2>&1
if not errorlevel 1 (
    python -X utf8 bot.py --token-dialog
    if errorlevel 1 pause
    exit /b
)
echo Python topilmadi. Python 3.9 yoki yangiroq versiyasini ornating.
pause
