@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
if not exist "app\data" mkdir "app\data" >nul 2>nul

rem ---- desktop shortcut with the logo icon, refreshed on EVERY start so it always points at this folder,
rem ---- detached so it can never delay the app. It also removes an old shortcut that still points at a previous copy.
if not exist "app\make_shortcut.ps1" goto launch
if not exist "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" goto launch
start "" /b "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0app\make_shortcut.ps1" -Root "%~dp0." >> "app\data\start-log.txt" 2>&1

:launch
if not exist "python\python.exe" goto nopython
echo Starting attendance dashboard... (close this window to stop)
"python\python.exe" app\main.py
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" goto failed
exit /b 0

:failed
echo.
echo The program stopped with error code %RC%.
echo Details are in: app\data\start-log.txt
pause
exit /b %RC%

:nopython
echo ERROR: the python folder is missing. Extract the whole ZIP again.
pause
exit /b 1
