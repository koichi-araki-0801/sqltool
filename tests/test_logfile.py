import getpass
import os

from sqltool.logfile import LogFile


def test_logfile_appends_and_user_line(tmp_path):
    log = LogFile(tmp_path / "logs")
    log.write("INFO", "はじめ")
    log.write("WARN", "つぎ")
    files = list((tmp_path / "logs").glob("*.log"))
    assert len(files) == 1
    assert len(files[0].stem) == 8 and files[0].stem.isdigit()
    raw = files[0].read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    lines = raw.decode("utf-8").split("\n")
    user = os.environ.get("USERNAME") or getpass.getuser()
    assert lines[0].endswith(f"[INFO] 利用者：{user}")
    assert lines[1].endswith("[INFO] はじめ")
    assert lines[2].endswith("[WARN] つぎ")
    assert lines[0][2] == ":" and lines[0][5] == ":" and lines[0][8:10] == " ["
    assert lines[3] == ""


def test_logfile_fallback(tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x")  # フォルダにできない
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    log = LogFile(blocker / "logs")
    log.write("ERROR", "だめ")
    log.write("INFO", "つづき")
    files = list((local / "sqltool" / "logs").glob("*.log"))
    assert len(files) == 1
    text = files[0].read_text(encoding="utf-8")
    assert "[ERROR] だめ" in text and "[INFO] つづき" in text and "利用者：" in text


def test_logfile_never_raises(tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    other = tmp_path / "other"
    other.write_text("x")
    monkeypatch.setenv("LOCALAPPDATA", str(other))
    LogFile(blocker / "logs").write("INFO", "x")


def test_logfile_fallback_after_partial_write_has_one_user_line(tmp_path, monkeypatch):
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    log = LogFile(tmp_path / "logs")
    real = log._append
    calls = []

    def flaky(line):
        calls.append(line)
        if len(calls) == 2:
            raise OSError("disk")
        real(line)

    monkeypatch.setattr(log, "_append", flaky)
    log.write("INFO", "x")
    text = "".join(f.read_text(encoding="utf-8") for f in tmp_path.rglob("*.log"))
    assert text.count("利用者：") == 1 and text.count("[INFO] x") == 1


def test_logfile_never_raises_on_non_oserror(tmp_path, monkeypatch):
    log = LogFile(tmp_path)
    monkeypatch.setattr(log, "_append", lambda line: (_ for _ in ()).throw(ValueError("x")))
    log.write("INFO", "x")
