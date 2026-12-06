# -*- mode: python ; coding: utf-8 -*-
# SQL 移行ツールを固める。既定は onefile、環境変数 ST_ONEDIR=1 で onedir。
# PySide6 の配下は使うものだけを残す（keep）。PySide6 の外（Python 本体・pyodbc など）は全部残す。
import os
import sys

ONEDIR = os.environ.get("ST_ONEDIR") == "1"

sys.path.insert(0, SPECPATH)  # noqa: F821  （PyInstaller が渡す）
from spec_keep import keep  # noqa: E402


a = Analysis(
    ["run_sqltool.py"],
    pathex=[],
    binaries=[],
    # QML は Qt のリソースにせず、ファイルのまま同梱する（作り方を簡単にするため）。
    datas=[("qml", "qml"), ("licenses", "licenses"), ("resources/sqltool.ico", "resources")],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    # 通信をしないので、Python の OpenSSL（_ssl・_hashlib と libcrypto・libssl）は要らない。
    excludes=["tkinter", "ssl", "_ssl", "_hashlib"],
    noarchive=False,
)
_before = sum(os.path.getsize(s) for _, s, _ in a.binaries + a.datas if os.path.isfile(s))
a.binaries = [x for x in a.binaries if keep(x[0])]
a.datas = [x for x in a.datas if keep(x[0])]
_after = sum(os.path.getsize(s) for _, s, _ in a.binaries + a.datas if os.path.isfile(s))
print(f"ST_COLLECTED_BYTES before={_before} after={_after}")
pyz = PYZ(a.pure)

if ONEDIR:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SqlTool", debug=False,
              strip=False, upx=False, console=False, icon="resources/sqltool.ico")
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="SqlTool")
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="SqlTool", debug=False,
              strip=False, upx=False, runtime_tmpdir=None, console=False,
              icon="resources/sqltool.ico")
