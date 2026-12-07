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


def _fake_build_root(tmp_path, monkeypatch):
    (tmp_path / "requirements.txt").write_text("x==1\n", encoding="utf-8")
    venv = tmp_path / ".venv-build"
    monkeypatch.setattr(build, "ROOT", tmp_path)
    monkeypatch.setattr(build, "VENV", venv)
    monkeypatch.setattr(build, "PY", venv / "Scripts" / "python.exe")
    monkeypatch.setattr(build, "WORK", tmp_path / "build")
    monkeypatch.setattr(build, "DIST", tmp_path / "dist" / "SqlTool")
    monkeypatch.setattr(build.setup_dev, "find_base_python", lambda: ["python"])
    monkeypatch.setattr(build.setup_dev, "require_313", lambda cmd: None)
    calls = []

    def fake_run(cmd):
        calls.append(cmd)
        if "venv" in cmd:  # python -m venv <dir>
            (venv / "Scripts").mkdir(parents=True)
            (venv / "Scripts" / "python.exe").write_text("", encoding="utf-8")
    monkeypatch.setattr(build, "run", fake_run)
    return venv, calls


def test_build_venv_is_reused_while_requirements_are_unchanged(tmp_path, monkeypatch):
    venv, calls = _fake_build_root(tmp_path, monkeypatch)
    build.prepare_venv(clean=False)
    assert any("pip" in c for c in calls) and (venv / build.STAMP_NAME).exists()
    calls.clear()
    build.prepare_venv(clean=False)
    assert calls == []  # 記録が今の requirements と一致すれば、導入を省く


def test_build_venv_is_recreated_when_requirements_change(tmp_path, monkeypatch):
    venv, calls = _fake_build_root(tmp_path, monkeypatch)
    build.prepare_venv(clean=False)
    (venv / "leftover.txt").write_text("消した依存の残り", encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("x==2\n", encoding="utf-8")
    calls.clear()
    build.prepare_venv(clean=False)
    assert not (venv / "leftover.txt").exists()  # 上書きでなく作り直す
    assert any("venv" in c for c in calls) and any("pip" in c for c in calls)


def test_bat_files_are_ascii_and_crlf():
    # cmd.exe は LF の bat や chcp 65001 の後で、多バイト文字のある行を途中で切って読む
    bats = sorted(ROOT.glob("*.bat")) + sorted((ROOT / "scripts").glob("*.bat"))
    assert {p.name for p in bats} == {"setup-dev.bat", "run.bat", "build.bat"}
    for p in bats:
        data = p.read_bytes()
        assert data.isascii(), p.name
        assert b"\n" not in data.replace(b"\r\n", b""), p.name
        assert b"chcp" not in data.lower(), p.name
