@echo off
rem One double-click: puts the Arabic shortcut on the Desktop.
rem All Arabic text lives in MakeShortcut.ps1 (UTF-8 with BOM). Keep this file ASCII.
setlocal
cd /d "%~dp0"
if not exist "%~dp0MakeShortcut.ps1" (
  echo MakeShortcut.ps1 is missing next to this file. Extract the ZIP again.
  pause
  exit /b 1
)
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "%~dp0MakeShortcut.ps1"
exit /b 0
