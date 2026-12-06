"""画面の試作（QML 版・使い捨て）。自前ポータル（euc-poc/selfportal/client）の部品と作りに合わせた。

起動:   uv run --no-project --with PySide6-Essentials==6.12.1 --with openpyxl python spike/app_qml.py
撮影:   ... python spike/app_qml.py --shot <フォルダ>   （ライト・ダーク × 通常・本番の 4 枚）
"""
from __future__ import annotations

import getpass
import json
import re
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QMetaObject, QObject, QSize, Qt, QTimer, QUrl, Property, Q_ARG, Slot
from PySide6.QtGui import QDesktopServices, QFont, QFontDatabase, QGuiApplication, QImage, QPainter
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtSvg import QSvgRenderer

HERE = Path(__file__).resolve().parent
QML_DIR = HERE / "qml"
FONT_CANDIDATES = ("BIZ UDPGothic", "Yu Gothic UI", "Meiryo")  # 自前ポータルの spclient/fonts.py と同じ
_COLOR_RE = re.compile(r"^[0-9a-fA-F]{6}$")


class IconProvider(QQuickImageProvider):
    """自前ポータルの spclient/icons.py と同じ方式（SVG の currentColor を置き換え、物理の画素で描く）。"""

    def __init__(self, icon_dir: Path):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._dir = icon_dir
        self._cache: dict[str, bytes] = {}

    def requestImage(self, id: str, size: QSize, requested: QSize) -> QImage:  # noqa: A002
        name, _, color = id.partition("/")
        want = requested if requested.isValid() and not requested.isEmpty() else QSize(24, 24)
        img = QImage(want, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        path = self._dir / f"{name}.svg"
        if not _COLOR_RE.match(color) or not path.is_file():
            return img
        if name not in self._cache:
            self._cache[name] = path.read_bytes()
        svg = self._cache[name].replace(b"currentColor", b"#" + color.encode("ascii"))
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        QSvgRenderer(QByteArray(svg)).render(painter)
        painter.end()
        if size is not None:
            size.setWidth(img.width())
            size.setHeight(img.height())
        return img


class Backend(QObject):
    def __init__(self):
        super().__init__()
        self._sources: list[dict] = []
        self._targets: list[dict] = []
        self._env_error = ""
        try:
            data = json.loads((HERE / "appconfig.json").read_text(encoding="utf-8"))
            self._sources = [e for e in data["sources"] if e.get("server")]
            self._targets = [e for e in data["targets"] if e.get("server")]
        except Exception as e:  # 試作なので広く拾う
            self._env_error = f"appconfig.json を読めませんでした: {e}"

    @Property("QVariantList", constant=True)
    def sources(self):
        return self._sources

    @Property("QVariantList", constant=True)
    def targets(self):
        return self._targets

    @Property(str, constant=True)
    def envError(self):
        return self._env_error

    @Property(str, constant=True)
    def userName(self):
        return getpass.getuser()

    @Property(str, constant=True)
    def defaultOut(self):
        return str(HERE / "out")

    @Slot(QUrl, result=str)
    def toLocalPath(self, url: QUrl) -> str:
        return str(Path(url.toLocalFile()))

    @Slot(str)
    def copyText(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)

    @Slot()
    def openLogFolder(self) -> None:
        folder = HERE / "logs"
        folder.mkdir(exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    @Slot(QUrl, "QVariantList", result="QVariantMap")
    def saveExcel(self, url: QUrl, rows):
        """表を Excel に書き出す。rows が空ならひな形（見出しと見本の 1 行）。"""
        path = Path(url.toLocalFile())
        try:
            import openpyxl
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "対象"
            ws.append(["移行元（DB.スキーマ.オブジェクト）", "移行先（省略時は移行元と同じ名前）", "前方一致（○）"])
            if rows:
                for r in rows:
                    ws.append([r[0], r[1], "○" if r[2] else ""])
            else:
                ws.append(["TrustDB.dbo.usp_Fee", "", ""])
            for col, w in zip("ABC", (40, 40, 14)):
                ws.column_dimensions[col].width = w
            wb.save(path)
            return {"ok": True, "name": path.name}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    @Slot(QUrl, result="QVariantMap")
    def loadExcel(self, url: QUrl):
        path = Path(url.toLocalFile())
        try:
            import openpyxl
            ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
            rows = []
            # 列：A 移行元の名前、B 移行先の名前（省略可）、C 前方一致（○・1・TRUE・Y で真）。名前は DB.スキーマ.オブジェクト
            for row in ws.iter_rows(min_row=2, values_only=True):
                cells = list(row[:3]) + [None] * (3 - len(row[:3]))
                vals = [("" if v is None else str(v).strip()) for v in cells]
                if any(vals[:2]):
                    vals[2] = vals[2].upper() in ("○", "1", "TRUE", "Y", "YES")
                    rows.append(vals)
            return {"ok": True, "rows": rows, "name": path.name}
        except Exception as e:
            return {"ok": False, "error": str(e)}


def main() -> int:
    shot_dir = None
    if "--shot" in sys.argv:
        shot_dir = Path(sys.argv[sys.argv.index("--shot") + 1])
        shot_dir.mkdir(parents=True, exist_ok=True)

    QQuickStyle.setStyle("Basic")
    app = QGuiApplication(sys.argv)
    family = next((f for f in FONT_CANDIDATES if f in set(QFontDatabase.families())), "")
    if family:
        app.setFont(QFont(family, 10))

    backend = Backend()
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(QML_DIR))
    engine.addImageProvider("icon", IconProvider(QML_DIR / "SqlTool" / "icons"))
    engine.rootContext().setContextProperty("backend", backend)
    engine.loadFromModule("SqlTool", "Main")
    if not engine.rootObjects():
        return 1
    win = engine.rootObjects()[0]

    if shot_dir:
        theme = engine.singletonInstance("SqlTool", "Theme")
        steps = [
            lambda: None,
            lambda: win.grabWindow().save(str(shot_dir / "1_ライト_通常.png")),
            lambda: theme.setProperty("dark", True),
            lambda: win.grabWindow().save(str(shot_dir / "2_ダーク_通常.png")),
            lambda: QMetaObject.invokeMethod(win, "demo"),
            lambda: None,
            lambda: win.grabWindow().save(str(shot_dir / "3_ダーク_実行中.png")),
            lambda: (theme.setProperty("dark", False), QMetaObject.invokeMethod(win, "setDry", Q_ARG("QVariant", False))),
            lambda: None, lambda: None, lambda: None, lambda: None, lambda: None, lambda: None, lambda: None, lambda: None,
            lambda: win.grabWindow().save(str(shot_dir / "4_ライト_実行後.png")),
            lambda: QMetaObject.invokeMethod(win, "demoPreview"),
            lambda: win.grabWindow().save(str(shot_dir / "5_ライト_対象の確認.png")),
            app.quit,
        ]

        def run(i=0):
            steps[i]()
            if i + 1 < len(steps):
                QTimer.singleShot(500, lambda: run(i + 1))

        QTimer.singleShot(800, run)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
