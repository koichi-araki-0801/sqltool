"""resources/sqltool.ico を作る（16/32/48/256px の PNG を ICO の入れ物に埋め込む）。

Qt の ICO の書き出しは 1 画像しか書けないので、入れ物は struct で組む。
使い方: .venv\Scripts\python.exe scripts\make_icon.py
"""
from __future__ import annotations

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "resources" / "sqltool.ico"
SIZES = (16, 32, 48, 256)
PRIMARY = "#3783b4"


def render_png(size: int) -> bytes:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(PRIMARY))
    r = size * 0.2
    p.drawRoundedRect(QRectF(0, 0, size, size), r, r)
    f = QFont("Segoe UI")
    f.setBold(True)
    f.setPixelSize(max(7, int(size * 0.46)))
    p.setFont(f)
    p.setPen(QColor("#ffffff"))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, "S")
    p.end()
    buf = QByteArray()
    dev = QBuffer(buf)
    dev.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(dev, "PNG")
    return bytes(buf.data())


def build_ico(pngs: list[tuple[int, bytes]]) -> bytes:
    head = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries, blobs = b"", b""
    for size, data in pngs:
        dim = 0 if size >= 256 else size  # 256 は 0 と書く
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    return head + entries + blobs


def main() -> int:
    app = QGuiApplication([])  # noqa: F841  字の描画に要る
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(build_ico([(s, render_png(s)) for s in SIZES]))
    print(f"{OUT.relative_to(ROOT)}: {OUT.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
