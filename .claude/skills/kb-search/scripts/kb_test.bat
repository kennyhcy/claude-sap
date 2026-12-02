@echo off
rem Start the kb-search index test web UI (Flask) using the KB venv python.
rem Vaults come from the kb_vaults env var. If it is not set, the user is
rem prompted to type vault name(s) (comma-separated, e.g. my-kb or a,b);
rem pressing Enter keeps it empty and kb_search.py uses its default.
setlocal

set "PY=%USERPROFILE%\.kb\.venv\Scripts\python.exe"
set "SCRIPT=%~dp0kb_test.py"

if not exist "%PY%" (
    echo ERROR: KB venv python not found: %PY%
    echo Run kb_setup.py first.
    pause
    exit /b 2
)
if not exist "%SCRIPT%" (
    echo ERROR: kb_test.py not found: %SCRIPT%
    pause
    exit /b 2
)

if "%kb_vaults%"=="" (
    set /p kb_vaults="Vault(s) to search (comma-separated, e.g. my-kb or a,b; Enter = default): "
)
echo kb_vaults=%kb_vaults%
echo Starting kb_test at http://127.0.0.1:5000  (Ctrl+C to stop)
"%PY%" -X utf8 "%SCRIPT%" %*

@pause
