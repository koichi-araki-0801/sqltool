"""ビルド（scripts/build.py・packaging/sqltool.spec）の形。"""
from pathlib import Path

import build

ROOT = Path(__file__).resolve().parent.parent


def test_parse_args():
    a = build.parse_args([])
    assert not a.clean and not a.no_pause
    a = build.parse_args(["clean", "--no-pause"])
    assert a.clean and a.no_pause


def test_parse_args_rejects_unknown_word():
    import pytest
    with pytest.raises(SystemExit):
        build.parse_args(["onefile"])


def test_spec_is_onedir_only():
    text = (ROOT / "packaging" / "sqltool.spec").read_text(encoding="utf-8")
    assert "COLLECT(" in text and "ST_ONEDIR" not in text and "upx=True" not in text


def test_no_uv_leftovers():
    assert not (ROOT / "uv.lock").exists() and not (ROOT / "build-requirements.txt").exists()
    assert not (ROOT / "SqlTool.spec").exists() and not (ROOT / "spec_keep.py").exists()
    assert "uv" not in (ROOT / "scripts" / "build.py").read_text(encoding="utf-8").split()


def test_failed_smoke_fails_the_build(monkeypatch):
    import argparse
    import subprocess
    monkeypatch.setattr(build, "prepare_venv", lambda clean: None)
    monkeypatch.setattr(build, "pyinstaller", lambda: 0)
    monkeypatch.setattr(build.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 1, "smoke: QML の警告 1 件", ""))
    assert build.build(argparse.Namespace(clean=False, no_pause=True)) != 0


def test_main_pauses_and_fails_when_build_raises(monkeypatch):
    def boom(args):
        raise PermissionError("dist\SqlTool\SqlTool.exe を使用中")
    paused = []
    monkeypatch.setattr(build, "build", boom)
    monkeypatch.setattr("builtins.input", lambda *a: paused.append(True))
    assert build.main([]) == 1
    assert paused == [True]
