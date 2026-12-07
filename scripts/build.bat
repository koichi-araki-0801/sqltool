@echo off
rem Build SqlTool as an onedir folder (dist\SqlTool\). Arguments are passed to scripts\build.py (e.g. build.bat clean).
rem build.py uses only the standard library and creates .venv-build from the base Python 3.13. It is started
rem with the development .venv like the other entry points; if .venv is missing or out of date, this stops.
rem
rem Keep this file ASCII-only and CRLF. cmd.exe misreads lines with multibyte characters (in LF files, and
rem after switching the console to code page 65001), so all Japanese messages are printed by the Python scripts, not by this file.
pushd "%~dp0.." || (
    echo [ERROR] Cannot change to the folder: "%~dp0.."
    pause
    exit /b 1
)
set "BASE_PY=python"
where py >nul 2>nul && py -3.13 -c "pass" >nul 2>nul && set "BASE_PY=py -3.13"
if exist ".venv\Scripts\python.exe" set "BASE_PY=.venv\Scripts\python.exe"
%BASE_PY% scripts\dev_venv.py --check || (
    popd
    pause
    exit /b 1
)
".venv\Scripts\python.exe" scripts\build.py %*
set "RC=%ERRORLEVEL%"
popd
exit /b %RC%
