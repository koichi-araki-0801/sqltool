@echo off
chcp 65001 >nul
rem SqlTool.exe を固める。引数は scripts\build.py にそのまま渡す（--onedir、--clean）。
cd /d "%~dp0.."
uv run python scripts\build.py %*
exit /b %ERRORLEVEL%
