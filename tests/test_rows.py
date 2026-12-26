import pytest
from openpyxl import Workbook

from sqltool.model import TargetRow, read_excel, validate, write_excel, write_template


def test_roundtrip(tmp_path):
    p = tmp_path / "a.xlsx"
    rows = [TargetRow("A.dbo.t1", "B.dbo.t1"), TargetRow("A.dbo.Fee_", "", True)]
    write_excel(p, rows)
    assert read_excel(p) == rows


def test_template_has_one_sample(tmp_path):
    p = tmp_path / "t.xlsx"
    write_template(p)
    assert read_excel(p) == [TargetRow("TrustDB.dbo.usp_Fee")]


def test_write_excel_without_rows_writes_only_header(tmp_path):
    from openpyxl import load_workbook
    p = tmp_path / "e.xlsx"
    write_excel(p, [])
    assert read_excel(p) == []
    wb = load_workbook(p)
    assert wb.active.max_row == 1 and wb.active["A1"].value.startswith("移行元")


def _book(tmp_path, data):
    wb = Workbook()
    ws = wb.active
    ws.append(["h1", "h2", "h3"])
    for r in data:
        ws.append(r)
    p = tmp_path / "b.xlsx"
    wb.save(p)
    return p


def test_prefix_truthy_values(tmp_path):
    vals = ["○", "〇", "◯", 1, "true", "Y", "yes", "×", 0, "FALSE", "n", "no", None]
    p = _book(tmp_path, [[f"A.dbo.t{i}", None, v] for i, v in enumerate(vals)])
    got = [r.prefix for r in read_excel(p)]
    assert got == [True] * 7 + [False] * 6


def test_prefix_unknown_mark_names_the_row(tmp_path):
    # 読めない印を「前方一致でない」と読むと、1 件だけの対象として黙って流れてしまう
    p = _book(tmp_path, [["A.dbo.t", None, "○"], ["A.dbo.u", None, "?"]])
    with pytest.raises(ValueError, match=r"^3 行目：前方一致の印「\?」を読めません（○ か空欄にしてください）$"):
        read_excel(p)


def test_skips_blank_rows(tmp_path):
    p = _book(tmp_path, [["A.dbo.x", None, None], [None, None, "○"], ["  ", "", None], [None, "B.dbo.y", None]])
    assert [(r.src, r.dst) for r in read_excel(p)] == [("A.dbo.x", ""), ("", "B.dbo.y")]


def test_numeric_cell_becomes_text(tmp_path):
    p = _book(tmp_path, [[123, 4.5, None]])
    r = read_excel(p)[0]
    assert (r.src, r.dst) == ("123", "4.5")


def test_validate_messages():
    rows = [TargetRow("A.dbo.t"), TargetRow(""), TargetRow("bad"), TargetRow("A.dbo.t", "x")]
    errs = validate(rows)
    assert errs[0] == "2 行目：移行元の名前を入れてください（移行先は省略できます）"
    assert errs[1].startswith("3 行目：")
    assert errs[2].startswith("4 行目：")
    assert len(errs) == 3
