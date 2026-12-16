@echo off
setlocal
set PYTHONUTF8=1
cd /d "%~dp0"
if not defined SCAFFOLD_DATA set "SCAFFOLD_DATA=%~dp0var"
where py >nul 2>nul
if errorlevel 1 goto usepython
py -3 runtime\launcher.py
goto finish
:usepython
where python >nul 2>nul
if errorlevel 1 goto missing
python runtime\launcher.py
:finish
if errorlevel 1 pause
exit /b
:missing
echo Please install Python 3.10+ from python.org and reopen this launcher.
pause
