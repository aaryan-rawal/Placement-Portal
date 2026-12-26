@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto run
where py >nul 2>nul
if errorlevel 1 (
 python -m venv .venv
) else (
 py -3 -m venv .venv
)
if errorlevel 1 goto fail
:run
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" local_start.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Setup failed. Check Python and the error above.
pause
exit /b 1
