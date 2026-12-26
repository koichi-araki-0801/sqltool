import threading
from pathlib import Path

import pyodbc
import pytest

from sqltool import catalog, model, transfer
from sqltool.model import ObjName, TargetRow


def test_temp_name_safe():
    n = transfer.temp_name(ObjName("D", "dbo", "顧客 x;--"))
    assert n.startswith("##swap_")
    assert n.replace("#", "").replace("_", "").isalnum()
    assert n.isascii()


def test_expected_count():
    assert transfer.expected_count(True, 3, 10) == 10
    assert transfer.expected_count(False, 3, 10) == 13


def test_columns_differ():
    assert not transfer.columns_differ(["a", "b"], ["a", "b"])
    assert transfer.columns_differ(["a", "b"], ["b", "a"])
    assert transfer.columns_differ(["a"], ["a", "b"])
    assert transfer.columns_differ(["a"], ["A2"])


def _target(src_conn, name):
    ts, errs = catalog.resolve(src_conn, [TargetRow(f"SqltoolA.dbo.{name}", "", False)])
    assert not errs
    return ts[0]


def _count(conn, table):
    return conn.cursor().execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def _temps(conn):
    return conn.cursor().execute("SELECT COUNT(*) FROM tempdb.sys.tables WHERE name LIKE '##swap[_]%'").fetchone()[0]


@pytest.fixture
def run(src_server, dst_server, src_conn, dst_conn, tmp_path):
    def go(name, delete=True, dry_run=False, cancel=None, dst=None):
        t = _target(src_conn, name)
        if dst:
            t.dst = model.parse_name(dst)
        return transfer.swap_table(src_server, dst_server, t, tmp_path, delete, dry_run, cancel or threading.Event())
    return go


@pytest.mark.db
def test_swap_replaces_rows(run, dst_conn):
    out = run("Fee")
    assert out.status == "ok", out.messages
    c = dst_conn("SqltoolA")
    assert _count(c, "dbo.Fee") == 10
    ids = [r[0] for r in c.cursor().execute("SELECT FeeId FROM dbo.Fee ORDER BY FeeId")]
    assert ids == list(range(1, 11))
    assert _temps(c) == 0


@pytest.mark.db
def test_swap_append_only(run, dst_conn):
    c = dst_conn("SqltoolA")
    cur = c.cursor()
    cur.execute("DELETE FROM dbo.Fee")
    cur.execute("SET IDENTITY_INSERT dbo.Fee ON")
    cur.execute("INSERT INTO dbo.Fee (FeeId, Amount, Note) VALUES (101,1,N'x'),(102,2,N'y'),(103,3,N'z')")
    cur.execute("SET IDENTITY_INSERT dbo.Fee OFF")
    c.commit()
    out = run("Fee", delete=False)
    assert out.status == "ok", out.messages
    assert _count(c, "dbo.Fee") == 13


@pytest.mark.db
def test_swap_dry_run_keeps_rows(run, dst_conn, tmp_path):
    out = run("Fee", dry_run=True)
    assert out.status == "ok", out.messages
    assert any(k == "DRY" for k, _ in out.messages)
    c = dst_conn("SqltoolA")
    assert _count(c, "dbo.Fee") == 3
    assert (tmp_path / "backup" / "SqltoolA.dbo.Fee.bcp").exists()
    assert _temps(c) == 0


@pytest.mark.db
def test_swap_twice_keeps_both_backups(run, dst_conn, dst_server, tmp_path):
    assert run("Fee").status == "ok"
    assert run("Fee").status == "ok"
    backups = tmp_path / "backup"
    assert sorted(p.name for p in backups.iterdir()) == ["SqltoolA.dbo.Fee.bcp", "SqltoolA.dbo.Fee_2.bcp"]
    # 1 つ目は、最初の入替の前の 3 行のまま
    c = dst_conn("SqltoolA")
    c.cursor().execute("SELECT TOP 0 * INTO ##swap_check FROM dbo.Fee")
    c.commit()
    transfer.run_bcp(transfer.in_cmd(dst_server, "##swap_check", backups / "SqltoolA.dbo.Fee.bcp"), threading.Event())
    assert _count(c, "##swap_check") == 3


@pytest.mark.db
def test_swap_fk_error_rolls_back(run, dst_conn):
    c = dst_conn("SqltoolA")
    c.cursor().execute("INSERT INTO dbo.Fee_Detail VALUES (1, 1)")
    c.commit()
    out = run("Fee")
    assert out.status == "error"
    assert "ROLLBACK" in out.messages[-1][1]
    assert _count(c, "dbo.Fee") == 3
    assert _temps(c) == 0


@pytest.mark.db
def test_swap_column_mismatch(run, dst_conn):
    out = run("Price")
    assert out.status == "error"
    assert out.messages[-1][1] == "SqltoolA.dbo.Price：移行元と列が違うため入替しません"


@pytest.mark.db
def test_swap_japanese_table(run, dst_conn, tmp_path):
    out = run("顧客")
    assert out.status == "ok", out.messages
    c = dst_conn("SqltoolA")
    assert _count(c, "dbo.顧客") == 3
    assert (tmp_path / "backup" / "SqltoolA.dbo.顧客.bcp").exists()


@pytest.mark.db
def test_swap_keeps_text_outside_the_oem_code_page(run, src_conn, dst_conn):
    # -n（ネイティブ）だと、varchar が端末の OEM コードページを通り、é が e に変わる
    ddl = "CREATE TABLE dbo.Cafe (Id int NOT NULL PRIMARY KEY, Name varchar(20) COLLATE Latin1_General_CI_AS NOT NULL)"
    for f in (src_conn, dst_conn):
        c = f("SqltoolA")
        c.cursor().execute(ddl)
        c.commit()
    s = src_conn("SqltoolA")
    s.cursor().execute("INSERT INTO dbo.Cafe VALUES (1, N'café')")
    s.commit()
    out = run("Cafe")
    assert out.status == "ok", out.messages
    assert dst_conn("SqltoolA").cursor().execute("SELECT Name FROM dbo.Cafe").fetchval() == "café"


@pytest.mark.db
def test_swap_row_count_mismatch_is_error(run, dst_conn, monkeypatch):
    real = transfer.run_bcp

    def fake(cmd, cancel):
        n = real(cmd, cancel)
        return n + 5 if cmd[2] == "out" and "[Fee]" in cmd[1] and "sqltool_src" in " ".join(cmd) else n

    monkeypatch.setattr(transfer, "run_bcp", fake)
    out = run("Fee")
    assert out.status == "error"
    assert out.messages[-1][1] == "SqltoolA.dbo.Fee：運んだ行数が合いません（移行元 15 行・取り込み 10 行）"
    assert _count(dst_conn("SqltoolA"), "dbo.Fee") == 3


@pytest.mark.db
def test_swap_cancel_before_start(run, dst_conn):
    ev = threading.Event()
    ev.set()
    out = run("Fee", cancel=ev)
    assert out.status == "error"
    assert "中止しました（ROLLBACK 済み）" in out.messages[-1][1]
    c = dst_conn("SqltoolA")
    assert _count(c, "dbo.Fee") == 3
    assert _temps(c) == 0


@pytest.mark.db
def test_swap_cancel_during_bcp_in_drops_temp(run, dst_conn, monkeypatch):
    import tempfile
    ev = threading.Event()
    real = transfer.run_bcp
    calls = []

    def fake(cmd, cancel):
        calls.append(cmd[2])
        if cmd[2] == "in":
            ev.set()  # 一時表を作った後、bcp in の直前に中止
        return real(cmd, cancel)

    monkeypatch.setattr(transfer, "run_bcp", fake)
    out = run("Fee", cancel=ev)
    assert calls == ["out", "out", "in"]
    assert out.status == "error" and "中止しました" in out.messages[-1][1]
    c = dst_conn("SqltoolA")
    assert _count(c, "dbo.Fee") == 3
    assert _temps(c) == 0
    assert not list(Path(tempfile.gettempdir()).glob("sqltool_swap_*"))


@pytest.mark.db
def test_swap_type_mismatch_changes_nothing(run, dst_conn, tmp_path):
    c = dst_conn("SqltoolA")
    c.cursor().execute("ALTER TABLE dbo.顧客 ALTER COLUMN 氏名 nvarchar(80) NOT NULL")
    c.commit()
    out = run("顧客")
    assert out.status == "error"
    assert out.messages[-1][1] == "SqltoolA.dbo.顧客：移行元と列の型が違うため入替しません（氏名：nvarchar(50) → nvarchar(80)）"
    assert _count(c, "dbo.顧客") == 0
    assert not (tmp_path / "backup").exists()


@pytest.mark.db
def test_swap_identity_gaps_kept(run, src_conn, dst_conn):
    s = src_conn("SqltoolA")
    s.cursor().execute("DELETE FROM dbo.Fee WHERE FeeId BETWEEN 2 AND 4")
    s.commit()
    out = run("Fee")
    assert out.status == "ok", out.messages
    ids = [r[0] for r in dst_conn("SqltoolA").cursor().execute("SELECT FeeId FROM dbo.Fee ORDER BY FeeId")]
    assert ids == [1, 5, 6, 7, 8, 9, 10]


@pytest.mark.db
def test_swap_rowversion_and_computed(run, src_conn, dst_conn):
    ddl = ("CREATE TABLE dbo.Ver (Id int NOT NULL PRIMARY KEY, A int NOT NULL, B AS (A * 2), RV rowversion)")
    for f in (src_conn, dst_conn):
        c = f("SqltoolA")
        c.cursor().execute(ddl)
        c.commit()
    s = src_conn("SqltoolA")
    s.cursor().execute("INSERT INTO dbo.Ver (Id, A) VALUES (1, 10), (2, 20)")
    s.commit()
    out = run("Ver")
    assert out.status == "ok", out.messages
    rows = dst_conn("SqltoolA").cursor().execute("SELECT Id, A, B FROM dbo.Ver ORDER BY Id").fetchall()
    assert [tuple(r) for r in rows] == [(1, 10, 20), (2, 20, 40)]


@pytest.mark.db
def test_swap_missing_dst_table_dry_run_is_skip(run, tmp_path):
    out = run("FeeX", dry_run=True)  # FeeX は移行先に無い
    assert out.status == "skip"
    assert out.messages == [("WARN", "SqltoolA.dbo.FeeX：移行先に表がありません（反映が dry-run のときは入替を確かめられません）")]
    assert not (tmp_path / "backup").exists()


@pytest.mark.db
def test_swap_missing_dst_table_is_error(run, tmp_path):
    out = run("FeeX")
    assert out.status == "error"
    assert out.messages == [("ERROR", "SqltoolA.dbo.FeeX：移行先に表がありません")]
    assert not (tmp_path / "backup").exists()


@pytest.mark.db
def test_swap_logs_backup_path(run, tmp_path):
    out = run("Fee", dry_run=True)
    path = tmp_path / "backup" / "SqltoolA.dbo.Fee.bcp"
    assert ("INFO", f"SqltoolA.dbo.Fee：退避しました（{path}）") in out.messages


@pytest.fixture
def check(src_server, dst_server, src_conn):
    def go(name):
        return transfer.check_table(src_server, dst_server, _target(src_conn, name))
    return go


@pytest.mark.db
def test_check_table_counts_only(check, dst_conn, tmp_path):
    out = check("Fee")
    assert out.status == "skip"
    assert out.messages == [("INFO", "SqltoolA.dbo.Fee：確認だけ行いました"
                                     "（移行元 10 行・移行先 3 行。本番の dry-run のため入替は流しません）")]
    c = dst_conn("SqltoolA")
    assert _count(c, "dbo.Fee") == 3
    assert _temps(c) == 0
    ident = c.cursor().execute("SELECT IDENT_CURRENT('dbo.Fee')").fetchone()[0]
    assert int(ident) == 3  # IDENTITY の現在値は進まない


@pytest.mark.db
def test_check_table_type_mismatch_is_error(check, dst_conn):
    c = dst_conn("SqltoolA")
    c.cursor().execute("ALTER TABLE dbo.顧客 ALTER COLUMN 氏名 nvarchar(80) NOT NULL")
    c.commit()
    out = check("顧客")
    assert out.status == "error"
    assert out.messages == [("ERROR", "SqltoolA.dbo.顧客：移行元と列の型が違うため入替しません（氏名：nvarchar(50) → nvarchar(80)）")]


@pytest.mark.db
def test_check_table_column_mismatch_and_missing(check):
    assert check("Price").messages == [("ERROR", "SqltoolA.dbo.Price：移行元と列が違うため入替しません")]
    out = check("FeeX")
    assert out.status == "skip"
    assert out.messages == [("WARN", "SqltoolA.dbo.FeeX：移行先に表がありません（反映が dry-run のときは入替を確かめられません）")]


# ---- ビュー越しの入替 ----------------------------------------------------

def _fail_identity_insert(cur, table, on):
    raise pyodbc.ProgrammingError("42000", "[42000] Cannot find the object")


@pytest.mark.db
def test_swap_view_to_view_replaces_rows(run, dst_conn, tmp_path):
    out = run("v_Memo")
    assert out.status == "ok", out.messages
    c = dst_conn("SqltoolA")
    rows = [tuple(r) for r in c.cursor().execute("SELECT MemoId, Body, BodyLen FROM dbo.Memo ORDER BY MemoId")]
    assert rows == [(1, "あ", 1), (2, "いい", 2), (3, "ううう", 3)]
    assert _temps(c) == 0
    assert (tmp_path / "backup" / "SqltoolA.dbo.v_Memo.bcp").exists()


@pytest.mark.db
def test_swap_view_append_only(run, dst_conn):
    out = run("v_Memo", delete=False)
    assert out.status == "ok", out.messages
    assert _count(dst_conn("SqltoolA"), "dbo.Memo") == 4


@pytest.mark.db
def test_swap_view_dry_run_keeps_rows(run, dst_conn):
    out = run("v_Memo", dry_run=True)
    assert out.status == "ok", out.messages
    assert any(k == "DRY" for k, _ in out.messages)
    assert _count(dst_conn("SqltoolA"), "dbo.Memo") == 1


@pytest.mark.db
def test_swap_view_to_table(run, dst_conn):
    out = run("v_顧客", dst="SqltoolA.dbo.顧客")
    assert out.status == "ok", out.messages
    assert _count(dst_conn("SqltoolA"), "dbo.顧客") == 3


@pytest.mark.db
def test_swap_view_identity_with_base_rights(run, dst_conn):
    out = run("v_FeeAll")  # 試験のアカウントは裏の表にも権限がある
    assert out.status == "ok", out.messages
    ids = [r[0] for r in dst_conn("SqltoolA").cursor().execute("SELECT FeeId FROM dbo.Fee ORDER BY FeeId")]
    assert ids == list(range(1, 11))


@pytest.mark.db
def test_swap_view_identity_without_rights_is_error(run, dst_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(transfer, "_set_identity_insert", _fail_identity_insert)
    out = run("v_FeeAll")
    assert out.status == "error"
    assert out.messages[-1][1].startswith(
        "SqltoolA.dbo.v_FeeAll：IDENTITY 列があるため入替しません（裏の表に IDENTITY_INSERT を掛けられません）：")
    assert _count(dst_conn("SqltoolA"), "dbo.Fee") == 3
    assert not (tmp_path / "backup" / "SqltoolA.dbo.v_FeeAll.bcp").exists()


@pytest.mark.db
def test_swap_view_column_mismatch(run, dst_conn):
    out = run("v_Memo", dst="SqltoolA.dbo.v_FeeAll")
    assert out.status == "error"
    assert out.messages[-1][1] == "SqltoolA.dbo.v_FeeAll：移行元と列が違うため入替しません"
    assert _count(dst_conn("SqltoolA"), "dbo.Fee") == 3


@pytest.mark.db
def test_swap_view_missing_dst(run, tmp_path):
    out = run("v_Memo", dst="SqltoolA.dbo.v_None")
    assert out.status == "error"
    assert out.messages == [("ERROR", "SqltoolA.dbo.v_None：移行先にビュー・表がありません")]
    out = run("v_Memo", dst="SqltoolA.dbo.v_None", dry_run=True)
    assert out.status == "skip"
    assert out.messages == [("WARN", "SqltoolA.dbo.v_None：移行先にビュー・表がありません（反映が dry-run のときは入替を確かめられません）")]


@pytest.mark.db
def test_swap_table_to_view_still_requires_table(run):
    out = run("Fee", dst="SqltoolA.dbo.v_FeeAll")
    assert out.status == "error"
    assert out.messages == [("ERROR", "SqltoolA.dbo.v_FeeAll：移行先に表がありません")]


@pytest.mark.db
def test_view_columns_as_view_only_user(src_conn, dst_conn):
    c = dst_conn("SqltoolA")
    cur = c.cursor()
    cur.execute("EXECUTE AS USER = 'sqltool_viewonly'")
    try:
        memo = _target(src_conn, "v_Memo")
        assert transfer._view_columns(cur, memo) == [
            ("MemoId", True, False, None), ("Body", True, False, None),
            ("BodyLen", False, False, None), ("Ver", False, False, None)]
        fee = transfer._view_columns(cur, _target(src_conn, "v_FeeAll"))
        assert fee[0] == ("FeeId", True, True, "[SqltoolA].[dbo].[Fee]")
        with pytest.raises(pyodbc.Error):
            transfer._set_identity_insert(cur, fee[0][3], True)
    finally:
        cur.execute("REVERT")


@pytest.mark.db
def test_check_table_view_counts_only(check):
    out = check("v_Memo")
    assert out.status == "skip", out.messages
    assert "移行元 3 行・移行先 1 行" in out.messages[-1][1]


@pytest.mark.db
def test_check_table_view_identity_without_rights_is_error(check, monkeypatch):
    monkeypatch.setattr(transfer, "_set_identity_insert", _fail_identity_insert)
    out = check("v_FeeAll")
    assert out.status == "error"
    assert out.messages[-1][1].startswith(
        "SqltoolA.dbo.v_FeeAll：IDENTITY 列があるため入替しません（裏の表に IDENTITY_INSERT を掛けられません）：")
