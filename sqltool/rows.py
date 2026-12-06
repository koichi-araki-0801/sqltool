"""対象の行（移行元・移行先・前方一致）と Excel の読み書き。"""
from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook, load_workbook

from sqltool.names import parse_name

_HEADERS = ["移行元（DB.スキーマ.オブジェクト）", "移行先（省略時は移行元と同じ名前）", "前方一致（○）"]
_TRUE = {"○", "1", "TRUE", "Y", "YES"}


@dataclass
class TargetRow:
    src: str
    dst: str = ""
    prefix: bool = False


def _text(v) -> str:
    return "" if v is None else str(v).strip()


def read_excel(path: Path) -> list[TargetRow]:
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        out = []
        for row in ws.iter_rows(min_row=2, max_col=3, values_only=True):
            cells = list(row) + [None] * (3 - len(row))
            src, dst = _text(cells[0]), _text(cells[1])
            if not src and not dst:
                continue
            out.append(TargetRow(src, dst, _text(cells[2]).upper() in _TRUE))
        return out
    finally:
        wb.close()


def write_excel(path: Path, rows: list[TargetRow]) -> None:
    """見出しと rows を書く。rows が空なら見出しだけ。"""
    wb = Workbook()
    ws = wb.active
    ws.append(_HEADERS)
    for r in rows:
        ws.append([r.src, r.dst, "○" if r.prefix else ""])
    for col, w in zip("ABC", (40, 40, 14)):
        ws.column_dimensions[col].width = w
    wb.save(path)


def write_template(path: Path) -> None:
    """ひな形：見出しと見本の 1 行。"""
    write_excel(path, [TargetRow("TrustDB.dbo.usp_Fee")])


def validate(rows: list[TargetRow]) -> list[str]:
    errors = []
    for n, r in enumerate(rows, 1):
        if not r.src.strip():
            errors.append(f"{n} 行目：移行元の名前を入れてください（移行先は省略できます）")
            continue
        for name in (r.src, r.dst):
            if not name.strip():
                continue
            try:
                parse_name(name)
            except ValueError as e:
                errors.append(f"{n} 行目：{e}")
                break
    return errors
