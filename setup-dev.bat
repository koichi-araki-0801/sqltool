@echo off
chcp 65001 >nul
rem 開発用の .venv を作る（中身は scripts\setup_dev.py）。引数はそのまま渡す（例: setup-dev.bat --clean）。
rem 基になる Python は py -3.13、無ければ PATH の python（3.13 系であること。違えば止まる）。
pushd "%~dp0" || (
    echo [エラー] フォルダへ移動できません: "%~dp0"
    pause
    exit /b 1
)
set "BASE_PY=python"
where py >nul 2>nul && py -3.13 -c "pass" >nul 2>nul && set "BASE_PY=py -3.13"
%BASE_PY% scripts\setup_dev.py %*
set "RC=%ERRORLEVEL%"
popd
if not "%RC%"=="0" echo [エラー] .venv を作れませんでした。
rem ダブルクリックで流したときに、結果を読む前に窓が閉じないよう、成否にかかわらず止まる
pause
exit /b %RC%
