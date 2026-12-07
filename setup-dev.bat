@echo off
rem Create the development .venv (the work is done by scripts\setup_dev.py). Arguments are passed through
rem (e.g. setup-dev.bat --clean). Base Python: "py -3.13", else "python" on PATH (must be 3.13).
rem
rem Keep this file ASCII-only and CRLF. cmd.exe misreads lines with multibyte characters (in LF files, and
rem after switching the console to code page 65001), so all Japanese messages are printed by the Python scripts, not by this file.
pushd "%~dp0" || (
    echo [ERROR] Cannot change to the folder: "%~dp0"
    pause
    exit /b 1
)
set "BASE_PY=python"
where py >nul 2>nul && py -3.13 -c "pass" >nul 2>nul && set "BASE_PY=py -3.13"
%BASE_PY% -c "pass" >nul 2>nul || (
    echo [ERROR] Python 3.13 was not found. Install Python 3.13 and run this again.
    popd
    pause
    exit /b 1
)
%BASE_PY% scripts\setup_dev.py %*
set "RC=%ERRORLEVEL%"
popd
rem Pause on success too, so the result can be read when this file is double-clicked.
pause
exit /b %RC%
