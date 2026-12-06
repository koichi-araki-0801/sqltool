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

    @property
    def folder(self) -> Path:
        """今書いている場所（書けずに LOCALAPPDATA へ替えたあとはそちら）。"""
        return self._folder

    def _append(self, line: str) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        path = self._folder / f"{datetime.now():%Y%m%d}.log"
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(line + "\n")

    def _line(self, kind: str, msg: str) -> str:
        return f"{datetime.now():%H:%M:%S} [{kind}] {msg}"

    def write(self, kind: str, msg: str) -> None:
        with self._lock:
            try:
                pending = []
                if not self._started:
                    user = os.environ.get("USERNAME") or getpass.getuser()
                    pending.append(self._line("INFO", f"利用者：{user}"))
                pending.append(self._line(kind, msg))
                self._started = True
                self._flush(pending)
            except Exception:  # noqa: BLE001 - ログで本体を止めない
                return

    def _flush(self, pending: list[str]) -> None:
        # 書けた行は pending から外す。替えた先では残りだけを書く（利用者の行を二重にしない）
        try:
            while pending:
                self._append(pending[0])
                pending.pop(0)
        except OSError:
            base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
            self._folder = Path(base) / "sqltool" / "logs"
            while pending:
                self._append(pending[0])
                pending.pop(0)
