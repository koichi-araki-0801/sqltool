"""QML のアイコン（image://icon/<名前>/<色>）。自前ポータルの spclient/icons.py と同じ方式で、
SVG の currentColor を置き換え、物理の画素で描く。"""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtSvg import QSvgRenderer

PROVIDER_ID = "icon"
_COLOR_RE = re.compile(r"^[0-9a-fA-F]{6}$")


class IconProvider(QQuickImageProvider):
    def __init__(self, icon_dir: Path):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._dir = Path(icon_dir)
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
