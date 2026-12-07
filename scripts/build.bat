@echo off
chcp 65001 >nul
rem SqlTool を onedir に固める（dist\SqlTool\）。引数は scripts\build.py にそのまま渡す（例: build.bat clean）。
rem build.py 自身は標準ライブラリだけを使い、ビルド用の .venv-build は基になる Python 3.13 から作る。
rem 起動はほかの入口とそろえて開発用の .venv の Python で行う。.venv が無い・古いときは止まる。
pushd "%~dp0.." || (
    echo [エラー] フォルダへ移動できません: "%~dp0.."
    pause
    exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
    echo [エラー] .venv がありません。setup-dev.bat を実行してください。
    popd
    pause
    exit /b 1
)
".venv\Scripts\python.exe" scripts\dev_venv.py --check || (
    popd
    pause
    exit /b 1
)
".venv\Scripts\python.exe" scripts\build.py %*
set "RC=%ERRORLEVEL%"
popd
exit /b %RC%
