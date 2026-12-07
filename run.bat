@echo off
chcp 65001 >nul
rem pushd にする理由: cmd.exe は UNC パスをカレントディレクトリにできず、cd /d では後続の相対パスが失敗する。
rem pushd は UNC を一時ドライブレターへ自動でマップする。
pushd "%~dp0" || (
    echo [エラー] フォルダへ移動できません: "%~dp0"
    pause
    exit /b 1
)
rem 開発用の .venv の Python で起動する。.venv が無い・古いときは setup-dev.bat を案内して止める
rem （グローバルの Python へは戻らない）。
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
rem 待たずに起動して窓を閉じる。直後の popd が pushd の一時ドライブを外しても困らないよう、
rem 作業フォルダーと実行ファイルは %~dp0 そのもの（UNC のときは UNC のまま）で渡す。
start "" /D "%~dp0." "%~dp0.venv\Scripts\pythonw.exe" "%~dp0run.py" %*
popd
exit /b 0
