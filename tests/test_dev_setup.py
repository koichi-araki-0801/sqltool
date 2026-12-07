"""開発用の .venv の鮮度の判定（scripts/dev_venv.py）と作り方（scripts/setup_dev.py）。"""
import json
import re
from pathlib import Path

import pytest

import dev_venv
import setup_dev

ROOT = Path(__file__).resolve().parent.parent


def test_digest_ignores_comments_blank_lines_and_order(tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("# head\nfoo==1.0\n\nbar==2.0  # why\n", encoding="utf-8")
    b.write_bytes(b"bar==2.0\r\nfoo==1.0\r\n")
    assert dev_venv.file_digest(a) == dev_venv.file_digest(b)


def test_digest_changes_with_version(tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("foo==1.0\n", encoding="utf-8")
    d1 = dev_venv.file_digest(a)
    a.write_text("foo==1.1\n", encoding="utf-8")
    assert dev_venv.file_digest(a) != d1


def test_check_missing_venv_stale_and_fresh(tmp_path):
    for n in dev_venv.REQUIREMENTS:
        (tmp_path / n).write_text("x==1\n", encoding="utf-8")
    assert "setup-dev.bat" in dev_venv.check(tmp_path)  # .venv が無い
    (tmp_path / ".venv").mkdir()
    assert "setup-dev.bat" in dev_venv.check(tmp_path)  # stamp が無い
    (tmp_path / ".venv" / dev_venv.STAMP_NAME).write_text(
        json.dumps(dev_venv.current_digests(tmp_path)), encoding="utf-8")
    assert dev_venv.check(tmp_path) is None  # 最新
    (tmp_path / "requirements.txt").write_text("x==2\n", encoding="utf-8")
    assert "setup-dev.bat" in dev_venv.check(tmp_path)  # 版が変わった


def test_check_broken_stamp_is_stale(tmp_path):
    for n in dev_venv.REQUIREMENTS:
        (tmp_path / n).write_text("x==1\n", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / dev_venv.STAMP_NAME).write_text("{壊れた", encoding="utf-8")
    assert "setup-dev.bat" in dev_venv.check(tmp_path)


def test_require_313_rejects_other_versions(monkeypatch):
    monkeypatch.setattr(setup_dev, "python_version", lambda cmd: (3, 12))
    with pytest.raises(SystemExit, match="3.13"):
        setup_dev.require_313(["python"])


def test_require_313_accepts_313(monkeypatch):
    monkeypatch.setattr(setup_dev, "python_version", lambda cmd: (3, 13))
    setup_dev.require_313(["python"])


def test_find_base_python_falls_back_to_python(monkeypatch):
    monkeypatch.setattr(setup_dev.shutil, "which", lambda name: None)
    assert setup_dev.find_base_python() == ["python"]


def test_pinned_files_have_only_exact_pins():
    for n in dev_venv.REQUIREMENTS:
        lines = dev_venv.normalized_lines((ROOT / n).read_text(encoding="utf-8"))
        assert lines, n
        for line in lines:
            assert re.fullmatch(r"[A-Za-z0-9_.\-]+==[A-Za-z0-9_.]+( ;.*)?", line), line


def test_clean_clears_stamp_before_removing_venv(tmp_path, monkeypatch, capsys):
    for n in dev_venv.REQUIREMENTS:
        (tmp_path / n).write_text("x==1\n", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    stamp = tmp_path / ".venv" / dev_venv.STAMP_NAME
    stamp.write_text(json.dumps(dev_venv.current_digests(tmp_path)), encoding="utf-8")
    monkeypatch.setattr(setup_dev, "ROOT", tmp_path)
    monkeypatch.setattr(setup_dev, "VENV", tmp_path / ".venv")
    monkeypatch.setattr(setup_dev, "find_base_python", lambda: ["python"])
    monkeypatch.setattr(setup_dev, "require_313", lambda cmd: None)

    def locked(path, *a, **k):
        raise PermissionError("使用中")
    monkeypatch.setattr(setup_dev.shutil, "rmtree", locked)
    assert setup_dev.main(["--clean"]) == 1
    assert not stamp.exists()
    assert dev_venv.check(tmp_path) is not None
    assert "使用中" in capsys.readouterr().err
