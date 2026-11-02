@echo off
rem ============================================================
rem  kb_setup.bat — one-command initialization of the kb data folder (~/.kb)
rem  (Prompts for the vault directory, then runs kb_setup.py:
rem   config -> model -> venv -> download -> index)
rem  Double-click or run from cmd; no arguments needed.
rem ============================================================
setlocal
chcp 65001 >nul

echo ============================================
echo  kb setup (local knowledge-base search)
echo  KB search tool initialization (data folder: %USERPROFILE%\.kb)
echo ============================================
echo.

set "VAULT="
set /p VAULT=Knowledge-base root directory (md files) to be vectorized:
if "%VAULT%"=="" (
    echo [setup] ERROR: no vault path entered
    pause
    exit /b 2
)

set "KBNAME="
set /p KBNAME=KB name (lowercase kebab-case, empty = default):
if "%KBNAME%"=="" set "KBNAME=default"

echo.
echo [setup] vault = %VAULT%
echo [setup] kb name = %KBNAME%
echo.

python "%~dp0kb_setup.py" --name "%KBNAME%" --vault "%VAULT%"

if errorlevel 1 (
    echo.
    echo [setup] FAILED — see messages above; fix and rerun this bat.
    pause
    exit /b 1
)

echo.
echo [setup] Done.
echo AI-tool integration: nothing to configure — the kb data folder defaults to %USERPROFILE%\.kb
pause
