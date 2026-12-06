"""起動。`--smoke` は画面を読んで約 2 秒で閉じる（窓を出さずに確かめるためだけ）。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QtMsgType, QTimer, qInstallMessageHandler
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from sqltool.icons import PROVIDER_ID, IconProvider

FONT_CANDIDATES = ("BIZ UDPGothic", "Yu Gothic UI", "Meiryo")  # 自前ポータルの spclient/fonts.py と同じ
_REPO = Path(__file__).resolve().parent.parent


def base_dir() -> Path:
    """appconfig.json・logs・out を置く場所。exe なら exe のフォルダ。"""
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else _REPO


def resource_dir() -> Path:
    """qml を読む場所。exe（PyInstaller）なら展開先。"""
    return Path(getattr(sys, "_MEIPASS", _REPO)) if getattr(sys, "frozen", False) else _REPO


def create_engine(backend, resources: Path) -> QQmlApplicationEngine:
    qml_dir = Path(resources) / "qml"
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(qml_dir))
    engine.addImageProvider(PROVIDER_ID, IconProvider(qml_dir / "SqlTool" / "icons"))
    engine.rootContext().setContextProperty("backend", backend)
    engine.loadFromModule("SqlTool", "Main")
    return engine


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    smoke = "--smoke" in argv
    warnings: list[str] = []
    if smoke:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        # offscreen は Qt の fonts フォルダを探す（Qt は字を同梱しない）ので、Windows の字を指す
        os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

        def handler(mode, context, message):
            if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
                warnings.append(message)
                print(message, file=sys.stderr)

        qInstallMessageHandler(handler)

    from sqltool.bridge import Bridge  # Qt の設定の後に読む

    QQuickStyle.setStyle("Basic")
    app = QGuiApplication(argv)
    family = next((f for f in FONT_CANDIDATES if f in set(QFontDatabase.families())), "")
    if family:
        app.setFont(QFont(family, 10))

    base = base_dir()
    backend = Bridge(base / "appconfig.json", base / "logs", base / "out")
    engine = create_engine(backend, resource_dir())
    if not engine.rootObjects():
        return 1
    if smoke:
        QTimer.singleShot(2000, app.quit)
    code = app.exec()
    # 安全網：画面が止めずに閉じた場合も、仕事に中止を伝えて待つ（bcp の子を置き去りにしない）
    if not backend.shutdown(30):
        print("処理が 30 秒で止まりませんでした", file=sys.stderr)
    del engine  # backend より先に消す（逆だと、残った画面が null の backend を読んで警告を出す）
    if smoke:
        print(f"smoke: QML の警告 {len(warnings)} 件")
        return 1 if warnings else code
    return code
