# -*- mode: python ; coding: utf-8 -*-
# SQL 移行ツールを onedir で固める（dist\SqlTool\SqlTool.exe と _internal\）。scripts\build.py から呼ぶ。
# PySide6 の配下は使うものだけを残す（keep）。PySide6 の外（Python 本体・pyodbc など）は全部残す。
import os
import sys

ROOT = os.path.dirname(SPECPATH)  # noqa: F821  （SPECPATH は PyInstaller が渡す。この spec は packaging\ にある）
sys.path.insert(0, SPECPATH)  # noqa: F821
from spec_keep import keep  # noqa: E402


def here(*parts):
    return os.path.join(ROOT, *parts)


a = Analysis(
    [here("run.py")],
    pathex=[ROOT],
    binaries=[],
    # QML は Qt のリソースにせず、ファイルのまま同梱する（作り方を簡単にするため）。
    datas=[(here("qml"), "qml"), (here("licenses"), "licenses"),
           (here("resources", "sqltool.ico"), "resources")],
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

# upx は使わない（Qt の DLL を壊すことがあり、ウイルス対策ソフトの誤検知も増えるため）。
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SqlTool", debug=False,
          strip=False, upx=False, console=False, icon=here("resources", "sqltool.ico"))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="SqlTool")
