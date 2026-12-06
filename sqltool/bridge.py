"""QML から見える backend。設定・Excel・ログ・クリップボードと、仕事（jobs）の起動を受け持つ。

仕事は別のスレッドで流し、画面のスレッドを止めない。合図（log・progress・finished・previewReady・
needsLargeConfirm）は、いったん内側の合図で画面のスレッドに送ってから出す（queued）。
"""
from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Property, QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication

from sqltool import db, jobs, rows as rowsmod
from sqltool.config import AppConfig, ConfigError, load_config
from sqltool.logfile import LogFile
from sqltool.runner import Ops

BUSY = "処理中です"


class Bridge(QObject):
    log = Signal(str, str)
    progress = Signal(int, int, str)
    finished = Signal(int, int, int, int, bool)
    previewReady = Signal("QVariantMap")
    needsLargeConfirm = Signal(int, int)
    runningChanged = Signal()

    # 別のスレッドから画面のスレッドへ渡す内側の合図
    _logQ = Signal(str, str)
    _progressQ = Signal(int, int, str)
    _doneQ = Signal(str, object)

    def __init__(self, config_path: Path, log_dir: Path, default_out: Path,
                 connect: Callable = db.connect):
        super().__init__()
        self._log_dir = Path(log_dir)
        self._logfile = LogFile(self._log_dir)
        self._default_out = Path(default_out)
        self._connect = connect
        self._running = False
        self._cancel = threading.Event()
        self._diffs: list[list[str]] = []
        self._thread: threading.Thread | None = None
        self._config_error = ""
        try:
            self._cfg = load_config(Path(config_path))
        except ConfigError as e:
            self._cfg = AppConfig()
            self._config_error = str(e)
        self._logQ.connect(self.log, Qt.ConnectionType.QueuedConnection)
        self._progressQ.connect(self.progress, Qt.ConnectionType.QueuedConnection)
        self._doneQ.connect(self._on_done, Qt.ConnectionType.QueuedConnection)

    # ---- 読み取り ----
    @Property("QVariantList", constant=True)
    def sources(self):
        return [{"server": s.server, "production": s.production} for s in self._cfg.sources]

    @Property("QVariantList", constant=True)
    def targets(self):
        return [{"server": s.server, "production": s.production} for s in self._cfg.targets]

    @Property(str, constant=True)
    def configError(self):
        return self._config_error

    @Property(str, constant=True)
    def defaultOut(self):
        return str(self._default_out)

    def _get_running(self) -> bool:
        return self._running

    running = Property(bool, _get_running, notify=runningChanged)

    def _set_running(self, value: bool) -> None:
        if self._running != value:
            self._running = value
            self.runningChanged.emit()

    # ---- ログ ----
    @Slot(str, str)
    def writeLog(self, kind: str, msg: str) -> None:
        """画面のスレッドから。ファイルに書き、log を出す。"""
        self._logfile.write(kind, msg)
        self.log.emit(kind, msg)

    def _log_from_worker(self, kind: str, msg: str) -> None:
        self._logfile.write(kind, msg)
        self._emit_safely(self._logQ, kind, msg)

    @staticmethod
    def _emit_safely(signal, *args) -> None:
        """終わるときに Bridge が先に消えていても、仕事のスレッドを例外で落とさない。"""
        try:
            signal.emit(*args)
        except RuntimeError:
            pass

    # ---- 小物 ----
    @Slot(QUrl, result=str)
    def toLocalPath(self, url: QUrl) -> str:
        return str(Path(url.toLocalFile()))

    @Slot(str)
    def copyText(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)

    @Slot()
    def openLogFolder(self) -> None:
        folder = self._logfile.folder  # 書けずに替えたあとは替えた先
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    @Slot(QUrl, "QVariantList", result="QVariantMap")
    def saveExcel(self, url: QUrl, rows):
        """表を Excel に書き出す。空の行は書かない。書く行が無ければ見出しだけ。"""
        got = [rowsmod.TargetRow(str(r[0] or "").strip(), str(r[1] or "").strip(), r[2] is True) for r in rows or []]
        return self._save(url, lambda p: rowsmod.write_excel(p, [r for r in got if r.src or r.dst]))

    @Slot(QUrl, result="QVariantMap")
    def saveTemplate(self, url: QUrl):
        """ひな形（見出しと見本の 1 行）を書き出す。"""
        return self._save(url, rowsmod.write_template)

    @staticmethod
    def _save(url: QUrl, write) -> dict:
        path = Path(url.toLocalFile())
        try:
            write(path)
            return {"ok": True, "name": path.name, "error": ""}
        except Exception as e:  # noqa: BLE001 - 画面に出す
            return {"ok": False, "name": path.name, "error": str(e)}

    @Slot(QUrl, result="QVariantMap")
    def loadExcel(self, url: QUrl):
        path = Path(url.toLocalFile())
        try:
            got = rowsmod.read_excel(path)
            return {"ok": True, "rows": [[r.src, r.dst, r.prefix] for r in got], "name": path.name, "error": ""}
        except Exception as e:  # noqa: BLE001 - 画面に出す
            return {"ok": False, "rows": [], "name": path.name, "error": str(e)}

    # ---- 仕事 ----
    def _servers(self, src_index: int, dst_index: int):
        """仕事を始められるか確かめ、(移行元, 移行先) を返す。だめなら log を出して None。"""
        if self._config_error:
            self.writeLog("ERROR", self._config_error)
            return None
        if self._running:
            self.writeLog("WARN", BUSY)
            return None
        if not (0 <= src_index < len(self._cfg.sources) and 0 <= dst_index < len(self._cfg.targets)):
            self.writeLog("ERROR", "移行元と移行先のサーバーを選んでください")
            return None
        return self._cfg.sources[src_index], self._cfg.targets[dst_index]

    def _spawn(self, kind: str, work: Callable[[], object]) -> None:
        self._set_running(True)

        def body():
            try:
                result = work()
            except Exception as e:  # noqa: BLE001 - 仕事の外の失敗も画面に出す
                self._log_from_worker("ERROR", f"処理に失敗しました：{e}")
                result = None
            self._emit_safely(self._doneQ, kind, result)

        self._thread = threading.Thread(target=body, name=f"sqltool-{kind}", daemon=True)
        self._thread.start()

    @Slot(int, int, "QVariantList", result=bool)
    def preview(self, src_index: int, dst_index: int, rows) -> bool:
        servers = self._servers(src_index, dst_index)
        if servers is None:
            return False
        src, dst = servers
        raw = list(rows or [])
        limit = self._cfg.large_table_rows
        self._spawn("preview", lambda: jobs.preview(self._connect, src, dst, raw, limit, self._log_from_worker))
        return True

    @Slot(int, result="QVariantList")
    def diffLines(self, index: int) -> list:
        return list(self._diffs[index]) if 0 <= index < len(self._diffs) else []

    @Slot(int, int, "QVariantList", "QVariantMap", str, bool, result=bool)
    def start(self, src_index: int, dst_index: int, rows, ops, out_dir: str, confirm_large: bool) -> bool:
        servers = self._servers(src_index, dst_index)
        if servers is None:
            return False
        src, dst = servers
        ops = dict(ops or {})
        o = Ops(extract=bool(ops.get("extract")), apply=bool(ops.get("apply")), swap=bool(ops.get("swap")),
                delete=bool(ops.get("delete")), dry_run=bool(ops.get("dryRun", True)))
        out = Path(out_dir.strip()) if out_dir and out_dir.strip() else self._default_out
        raw = list(rows or [])
        limit = self._cfg.large_table_rows
        self._cancel = cancel = threading.Event()
        self._spawn("start", lambda: jobs.start(self._connect, src, dst, raw, o, out, limit, bool(confirm_large),
                                                self._log_from_worker,
                                                lambda *a: self._emit_safely(self._progressQ, *a), cancel))
        return True

    @Slot()
    def cancel(self) -> None:
        self._cancel.set()

    def shutdown(self, timeout: float = 30.0) -> bool:
        """終わるときの安全網。走っている仕事に中止を伝え、timeout 秒まで待つ。止まれば True。"""
        self._cancel.set()
        t = self._thread
        if t is None or not t.is_alive():
            return True
        t.join(timeout)
        return not t.is_alive()

    def _on_done(self, kind: str, result) -> None:
        """画面のスレッドで。running を下ろしてから結果の合図を出す。"""
        self._set_running(False)
        if kind == "preview":
            res = result if isinstance(result, jobs.PreviewResult) else jobs.PreviewResult(False, "処理に失敗しました")
            self._diffs = res.diffs
            self.previewReady.emit(res.to_qml())
            return
        if isinstance(result, jobs.StartResult):
            if result.large:
                self.needsLargeConfirm.emit(*result.large)
            elif result.summary:
                s = result.summary
                self.finished.emit(s.ok, s.error, s.skip, s.total, s.cancelled)
