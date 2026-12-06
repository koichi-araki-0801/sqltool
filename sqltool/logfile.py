"""日ごとのログのファイル。書けなければ LOCALAPPDATA 下の sqltool/logs に替える。"""
import getpass
import os
import threading
from datetime import datetime
from pathlib import Path


class LogFile:
    def __init__(self, folder: Path):
        self._folder = Path(folder)
        self._lock = threading.Lock()
        self._started = False

    def _append(self, line: str) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        path = self._folder / f"{datetime.now():%Y%m%d}.log"
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(line + "\n")

    def _line(self, kind: str, msg: str) -> str:
        return f"{datetime.now():%H:%M:%S} [{kind}] {msg}"

    def _write_lines(self, lines: list[str]) -> None:
        for line in lines:
            self._append(line)

    def write(self, kind: str, msg: str) -> None:
        with self._lock:
            lines = []
            if not self._started:
                user = os.environ.get("USERNAME") or getpass.getuser()
                lines.append(self._line("INFO", f"利用者：{user}"))
            lines.append(self._line(kind, msg))
            try:
                self._write_lines(lines)
            except OSError:
                base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
                self._folder = Path(base) / "sqltool" / "logs"
                try:
                    self._write_lines(lines)
                except OSError:
                    return  # ログで本体を止めない
            self._started = True
