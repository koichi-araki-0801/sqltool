"""SqlToolWindow（中に SqlToolPage）を偽の backend で読み、警告が無いことと、合図のつなぎを確かめる。"""
from PySide6.QtCore import Property, QMetaObject, QObject, Q_ARG, Q_RETURN_ARG, QtMsgType, QUrl, Signal, Slot
import pytest

from sqltool.main import create_engine, resource_dir
from sqltool.model import parse_name

BAD = (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg)


class FakeBackend(QObject):
    """bridge.Bridge と同じ名前のプロパティ・Slot・Signal を持つ偽物。呼ばれた引数を calls に残す。"""
    log = Signal(str, str)
    progress = Signal(int, int, str)
    finished = Signal(int, int, int, int, bool)
    previewReady = Signal("QVariantMap")
    runningChanged = Signal()

    def __init__(self, config_error="", targets=None):
        super().__init__()
        self._config_error = config_error
        self._targets = targets if targets is not None else [{"server": "DST", "production": False}]
        self._running = False
        self.calls: list[tuple] = []
        self.diff = ["- a", "+ b"]

    @Property("QVariantList", constant=True)
    def sources(self):
        return [] if self._config_error else [{"server": "SRC", "production": False}]

    @Property("QVariantList", constant=True)
    def targets(self):
        return [] if self._config_error else self._targets

    @Property(str, constant=True)
    def configError(self):
        return self._config_error

    @Property(str, constant=True)
    def defaultOut(self):
        return "C:\\out"

    def _get_running(self):
        return self._running

    def set_running(self, v):
        self._running = v
        self.runningChanged.emit()

    running = Property(bool, _get_running, notify=runningChanged)

    @Slot(QUrl, result="QVariantMap")
    def loadExcel(self, url):
        return {"ok": True, "rows": [], "name": "x.xlsx", "error": ""}

    @Slot(QUrl, "QVariantList", result="QVariantMap")
    def saveExcel(self, url, rows):
        self.calls.append(("saveExcel", rows))
        return {"ok": True, "name": "x.xlsx", "error": ""}

    @Slot(QUrl, result="QVariantMap")
    def saveTemplate(self, url):
        self.calls.append(("saveTemplate",))
        return {"ok": True, "name": "t.xlsx", "error": ""}

    @Slot(str)
    def copyText(self, text):
        self.calls.append(("copyText", text))

    @Slot()
    def openLogFolder(self):
        pass

    @Slot(QUrl, result=str)
    def toLocalPath(self, url):
        return url.toLocalFile()

    @Slot(str, str)
    def writeLog(self, kind, msg):
        self.calls.append(("writeLog", kind, msg))
        self.log.emit(kind, msg)

    @Slot(int, int, "QVariantList", result=bool)
    def preview(self, src, dst, rows):
        self.calls.append(("preview", src, dst, rows))
        return True

    @Slot(int, result="QVariantList")
    def diffLines(self, index):
        self.calls.append(("diffLines", index))
        return self.diff

    @Slot(int, int, "QVariantList", "QVariantMap", str, result=bool)
    def start(self, src, dst, rows, ops, out):
        self.calls.append(("start", src, dst, rows, ops, out))
        return True

    @Slot()
    def cancel(self):
        self.calls.append(("cancel",))


_ALIVE: list = []


@pytest.fixture(autouse=True)
def _drop_engines(qtbot):
    """エンジンを backend より先に消す（逆だと、残ったエンジンが null の backend を読んで警告を出す）。"""
    yield
    while _ALIVE:
        engine, backend, window, page = _ALIVE.pop()
        for root in engine.rootObjects():
            root.close()
        engine.deleteLater()
        qtbot.wait(20)
        del engine, backend, window, page


def _load(qtbot, backend):
    """(engine, 窓, 画面の本体) を返す。関数とプロパティは本体で、close と visible は窓で確かめる。"""
    engine = create_engine(backend, resource_dir())
    window = engine.rootObjects()[0] if engine.rootObjects() else None
    page = window.findChild(QObject, "sqlToolPage") if window else None
    # 窓の Python の包みも試験の終わりまで残す。窓の包みが先に消えると、本体の包みが
    # 「already deleted」になって読めなくなった（PySide の包みの扱い。窓そのものは残っている）
    _ALIVE.append((engine, backend, window, page))
    assert page is not None
    qtbot.wait(100)
    return engine, window, page


def _call(obj, method, *args):
    got = QMetaObject.invokeMethod(obj, method, Q_RETURN_ARG("QVariant"), *[Q_ARG("QVariant", a) for a in args])
    return got.toVariant() if hasattr(got, "toVariant") else got


def _logged(backend):
    return [(c[1], c[2]) for c in backend.calls if c[0] == "writeLog"]


def _find(root, name):
    return root.findChild(QObject, name)


def test_window_loads_without_warnings(qtbot, qtlog):
    backend = FakeBackend()
    _load(qtbot, backend)
    qtbot.wait(200)  # 遅れて出る束縛のエラーも拾う
    assert [r.message for r in qtlog.records if r.type in BAD] == []
    assert _logged(backend) == [("INFO", "起動しました"),
                                ("INFO", "appconfig.json を読みました（移行元 1 台・移行先 1 台）")]


def test_icons_come_from_the_provider(qtbot):
    # 画像プロバイダの名前（sqltool-icon）と Icon の image:// がそろっていれば、アイコンは読める（読み終わって大きさがある）
    _, window, _ = _load(qtbot, FakeBackend())
    images = window.findChildren(QObject, "iconImage")
    shown = [i for i in images if i.property("source").toString()]
    assert shown
    assert all(i.property("source").toString().startswith("image://sqltool-icon/") for i in shown)
    assert all(i.property("progress") == 1.0 and i.property("implicitWidth") > 0 for i in shown)


def test_config_error_disables_run_and_logs(qtbot, qtlog):
    backend = FakeBackend(config_error="appconfig.json の JSON が正しくありません")
    _, _, root = _load(qtbot, backend)
    _call(root, "addRow", ["D.dbo.T", "", False])
    assert _find(root, "runButton").property("enabled") is False
    assert _find(root, "previewButton").property("enabled") is False
    assert ("ERROR", "appconfig.json の JSON が正しくありません") in _logged(backend)
    assert [r.message for r in qtlog.records if r.type in BAD] == []


def test_run_starts_backend(qtbot):
    backend = FakeBackend()
    _, _, root = _load(qtbot, backend)
    _call(root, "addRow", ["[D].[dbo].[T]", "", True])
    _find(root, "runButton").clicked.emit()
    starts = [c for c in backend.calls if c[0] == "start"]
    assert len(starts) == 1
    _, src, dst, rows, ops, out = starts[0]
    assert (src, dst, out) == (0, 0, "C:\\out")
    assert rows == [["", "", False], ["D.dbo.T", "", True]]  # 起動時の空の行も送る（行の番号を表とそろえる）
    assert ops == {"extract": True, "apply": False, "swap": False, "delete": False, "dryRun": True}

    assert _find(root, "largeConfirm") is None


def test_run_without_ops_warns(qtbot):
    backend = FakeBackend()
    _, _, root = _load(qtbot, backend)
    _call(root, "addRow", ["D.dbo.T", "", False])
    _find(root, "opExtract").setProperty("checked", False)
    _call(root, "runSelected")
    assert ("WARN", "操作を 1 つ以上選んでください") in _logged(backend)
    assert not [c for c in backend.calls if c[0] == "start"]


def test_progress_finished_and_cancel(qtbot):
    backend = FakeBackend()
    _, _, root = _load(qtbot, backend)
    _call(root, "runSelected")  # start が True を返したので実行中（runActive）
    backend.set_running(True)
    assert _find(root, "stopButton").property("visible") is True
    backend.progress.emit(2, 5, "反映 D.dbo.T")
    assert root.property("done") == 2 and root.property("total") == 5
    assert root.property("current") == "反映 D.dbo.T"
    backend.log.emit("ERROR", "x")
    assert root.property("ngCount") == 1
    cancel = _find(root, "stopButton")
    cancel.clicked.emit()
    assert ("cancel",) in backend.calls
    assert cancel.property("text") == "中止しています…"
    backend.set_running(False)
    backend.finished.emit(1, 1, 0, 5, True)
    assert root.property("cancelRequested") is False
    assert root.property("runActive") is False


def test_preview_hides_stop_and_progress(qtbot):
    # 対象の確認は止められないので、中止のボタンも進み具合も出さない
    backend = FakeBackend()
    _, _, root = _load(qtbot, backend)
    _find(root, "previewButton").clicked.emit()
    backend.set_running(True)
    assert _find(root, "stopButton").property("visible") is False
    assert _find(root, "runButton").property("visible") is False


def _items_under(item):
    from PySide6.QtQuick import QQuickItem
    stack, out = [item], []
    while stack:
        it = stack.pop()
        out.append(it)
        stack.extend(it.childItems())
    return out


def test_preview_rows_show_warning_badges(qtbot, qtlog):
    backend = FakeBackend()
    _, _, root = _load(qtbot, backend)
    item = {"src": "SRC : D.dbo.T", "dst": "DST : D.dbo.T", "kind": "表", "rows": 5, "diff": "違う",
            "columnsDiffer": True, "tableDiffers": True, "identity": True,
            "missingPrincipals": ["role_read", "u1"], "error": ""}
    bad = {"src": "SRC : D.dbo.v", "dst": "DST : D.dbo.v", "kind": "ビュー", "rows": -1, "diff": "",
           "columnsDiffer": False, "tableDiffers": False, "identity": False,
           "missingPrincipals": [], "error": "接続できません"}
    plain = dict(bad, error="", diff="同じ")
    backend.previewReady.emit({"ok": True, "error": "", "items": [item, bad, plain]})
    dialog = _find(root, "previewDialog")
    qtbot.wait(100)
    items = _items_under(dialog.property("contentItem"))
    texts = [i.property("text") for i in items if type(i).__name__ != "QQuickText" and i.property("text") is not None]
    for want in ("列が違う", "表の定義が違う（反映しません）", "IDENTITY あり",
                 "移行先に無い権限の相手 2 件", "エラー", "エラー 1"):
        assert want in texts, want
    assert any(i.property("text") == "接続できません" and i.property("visible") for i in items)
    heights = sorted(i.property("height") for i in items if i.property("notes") is not None)
    assert heights == [36, 58, 58]
    assert [r.message for r in qtlog.records if r.type in BAD] == []


def test_close_while_running_cancels_then_closes(qtbot):
    backend = FakeBackend()
    _, window, root = _load(qtbot, backend)
    _call(root, "runSelected")
    backend.set_running(True)
    window.close()
    assert window.property("visible") is True
    assert ("cancel",) in backend.calls
    assert ("WARN", "処理中のため、止めてから閉じます") in _logged(backend)
    window.close()  # もう一度押しても、ログも中止も重ねない
    assert _logged(backend).count(("WARN", "処理中のため、止めてから閉じます")) == 1
    backend.set_running(False)
    qtbot.waitUntil(lambda: window.property("visible") is False, timeout=2000)


def test_blank_row_prefills_db_with_brackets(qtbot):
    _, _, root = _load(qtbot, FakeBackend())
    _call(root, "addRow", ["[My.DB].[dbo].[t]", "", False])
    _call(root, "addBlankRow")
    rows = _call(root, "rowList")
    assert rows[-1] == ["[My.DB].", "", False]
    _call(root, "addRow", ["Sales.dbo.t", "", False])
    _call(root, "addBlankRow")
    assert _call(root, "rowList")[-1] == ["Sales.", "", False]


def test_preview_ready_opens_dialog_and_reads_diff(qtbot, qtlog):
    backend = FakeBackend()
    _, _, root = _load(qtbot, backend)
    _call(root, "addRow", ["D.dbo.T", "", False])
    _find(root, "previewButton").clicked.emit()
    assert [c[0] for c in backend.calls].count("preview") == 1
    item = {"src": "SRC : D.dbo.T", "dst": "DST : D.dbo.T", "kind": "表", "rows": 5, "diff": "違う",
            "columnsDiffer": True, "missingPrincipals": ["role_read"], "error": ""}
    bad = dict(item, diff="", error="接続できません", columnsDiffer=False, missingPrincipals=[])
    backend.previewReady.emit({"ok": True, "error": "", "items": [item, bad]})
    dialog = _find(root, "previewDialog")
    assert dialog.property("opened") or dialog.property("visible")
    _call(dialog, "select", 0)
    qtbot.wait(50)
    assert ("diffLines", 0) in backend.calls
    backend.previewReady.emit({"ok": False, "error": "x", "items": []})
    assert [r.message for r in qtlog.records if r.type in BAD] == []


@pytest.mark.parametrize("given,want", [
    ("[TrustDB].[dbo].[usp_Fee]", "TrustDB.dbo.usp_Fee"),
    ("[a]]b].dbo.t", "a]b.dbo.t"),
    # 外すと別の名前になる部分は、角かっこを残す（点・角かっこ・前後の空白）
    ("[My.DB].[dbo].[t]", "[My.DB].dbo.t"),
    ("DB.dbo.[x[1]]]", "DB.dbo.[x[1]]]"),
    ("DB.dbo.[ a ]", "DB.dbo.[ a ]"),
])
def test_unbracket_keeps_the_name(qtbot, given, want):
    _, _, root = _load(qtbot, FakeBackend())
    got = _call(root, "unbracket", given)
    assert got == want
    assert parse_name(got) == parse_name(given)


def test_sql_is_shown_as_plain_text(qtbot):
    from PySide6.QtQml import QQmlExpression, qmlContext
    # 書式付きとして読むと、「a<b AND c>」がタグとみなされて画面から消える
    sql = "+   WHERE a<b AND c>d"
    backend = FakeBackend()
    backend.diff = [sql]
    _, _, root = _load(qtbot, backend)
    backend.log.emit("ERROR", sql)
    item = {"src": "S : D.dbo.T", "dst": "S : D.dbo.T<b>", "kind": "表", "rows": 5, "diff": "違う",
            "columnsDiffer": False, "missingPrincipals": [], "error": "a<b> の誤り"}
    backend.previewReady.emit({"ok": True, "error": "", "items": [item]})
    dialog = _find(root, "previewDialog")
    _call(dialog, "select", 0)
    qtbot.wait(100)
    names = {"logMessage", "diffTitle", "previewError", "previewSrc", "previewDst", "diffLine"}
    texts = [t for top in (root, dialog.property("contentItem")) for t in _items_under(top)
             if t.objectName() in names]
    assert {t.objectName() for t in texts} == names
    # textFormat の型は Python へ渡せないので、QML の式として比べる
    formats = {t.objectName(): QQmlExpression(qmlContext(t), t, "textFormat === Text.PlainText").evaluate()[0]
               for t in texts}
    assert formats == dict.fromkeys(names, True)
    assert [t.property("text") for t in texts if t.objectName() == "diffLine"] == [sql]


def test_template_button_uses_save_template(qtbot, qtlog):
    backend = FakeBackend()
    _, _, root = _load(qtbot, backend)
    dialog = _find(root, "templateDialog")
    assert dialog is not None
    dialog.accepted.emit()
    assert ("saveTemplate",) in backend.calls
    assert not any(c[0] == "saveExcel" for c in backend.calls)
    assert [r.message for r in qtlog.records if r.type in BAD] == []


# ---- 統合先のアプリを模す：窓の中の TabBar と StackLayout に、1 枚として SqlToolPage を置く ----
_HOST = b"""
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import SqlTool

ApplicationWindow {
    id: host
    width: 1200; height: 900
    visible: true
    property int closeAllowedCount: 0
    header: TabBar {
        id: bar
        currentIndex: 1
        TabButton { text: "Host" }
        TabButton { text: "SQL" }
    }
    StackLayout {
        anchors.fill: parent
        currentIndex: bar.currentIndex
        Item {}
        SqlToolPage {
            objectName: "sqlToolPage"
            backend: hostBackend
            showHeader: false
            onCloseAllowed: host.closeAllowedCount++
        }
    }
}
"""


def _load_in_host(qtbot, backend):
    from PySide6.QtQml import QQmlApplicationEngine

    from sqltool import ui

    engine = QQmlApplicationEngine()
    ui.install(engine, resource_dir())
    engine.rootContext().setContextProperty("hostBackend", backend)
    engine.loadData(_HOST, QUrl("host.qml"))
    window = engine.rootObjects()[0] if engine.rootObjects() else None
    page = window.findChild(QObject, "sqlToolPage") if window else None
    _ALIVE.append((engine, backend, window, page))
    assert page is not None
    qtbot.wait(100)
    return engine, window, page


def test_page_in_a_host_tab_opens_dialogs_and_asks_before_closing(qtbot, qtlog):
    backend = FakeBackend()
    _, window, page = _load_in_host(qtbot, backend)
    assert ("INFO", "起動しました") in _logged(backend)

    # 窓が無いと Popup は黙って開かない。統合先の窓の中では開くこと
    item = {"src": "SRC : D.dbo.T", "dst": "DST : D.dbo.T", "kind": "表", "rows": 5, "diff": "違う",
            "columnsDiffer": False, "missingPrincipals": [], "error": ""}
    backend.previewReady.emit({"ok": True, "error": "", "items": [item]})
    preview = _find(page, "previewDialog")
    qtbot.waitUntil(lambda: preview.property("opened") is True, timeout=2000)
    _call(preview, "select", 0)
    qtbot.wait(50)
    assert ("diffLines", 0) in backend.calls  # backend は id 付きで渡り、null になっていない

    # 閉じる前の問い合わせ：止まっていれば true。処理中なら中止を出して false、止まったら closeAllowed
    assert _call(page, "requestClose") is True
    _call(page, "runSelected")
    backend.set_running(True)
    assert _call(page, "requestClose") is False
    assert _call(page, "requestClose") is False  # 2 回目は中止もログも重ねない
    assert backend.calls.count(("cancel",)) == 1
    assert _logged(backend).count(("WARN", "処理中のため、止めてから閉じます")) == 1
    assert window.property("closeAllowedCount") == 0
    backend.set_running(False)
    qtbot.waitUntil(lambda: window.property("closeAllowedCount") == 1, timeout=2000)
    qtbot.wait(50)
    assert window.property("closeAllowedCount") == 1  # 1 回だけ
    assert _call(page, "requestClose") is True  # 止まったあとは閉じてよい
    assert [r.message for r in qtlog.records if r.type in BAD] == []
