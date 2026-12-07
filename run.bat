@echo off
rem Start SqlTool from source with the development .venv. If .venv is missing or out of date,
rem scripts\dev_venv.py tells the user to run setup-dev.bat and this file stops (never falls back to a global Python).
rem
rem Keep this file ASCII-only and CRLF. cmd.exe misreads lines with multibyte characters (in LF files, and
rem after switching the console to code page 65001), so all Japanese messages are printed by the Python scripts, not by this file.
rem pushd (not cd /d) because cmd.exe cannot use a UNC path as the current folder; pushd maps a drive letter.
pushd "%~dp0" || (
    echo [ERROR] Cannot change to the folder: "%~dp0"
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
rem Start without waiting. Pass %~dp0 itself (the UNC path when started from UNC) so the app keeps working
rem after popd removes the temporary drive letter.
start "" /D "%~dp0." "%~dp0.venv\Scripts\pythonw.exe" "%~dp0run.py" %*
popd
exit /b 0
