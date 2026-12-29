import threading
import time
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


# ---- 連鎖削除・ロック・確定 ----------------------------------------------

def _cascade(conn, action="CASCADE"):
    """Price を親にして、親の行が消えると連鎖する子の表を作る。"""
    cur = conn.cursor()
    cur.execute("IF OBJECT_ID('dbo.顧客_子') IS NOT NULL DROP TABLE dbo.顧客_子")
    cur.execute("IF NOT EXISTS (SELECT 1 FROM dbo.顧客) INSERT INTO dbo.顧客 VALUES (1, N'元')")
    cur.execute("CREATE TABLE dbo.顧客_子 (Id int NOT NULL PRIMARY KEY, 親 int NULL "
                f"REFERENCES dbo.顧客(顧客ID) ON DELETE {action})")
    cur.execute("INSERT INTO dbo.顧客_子 VALUES (1, 1)")
    conn.commit()


@pytest.mark.db
def test_cascade_children_needs_view_definition(dst_conn):
    c = dst_conn("SqltoolA")
    _cascade(c)
    cur = c.cursor()
    parent, plain = ObjName("SqltoolA", "dbo", "顧客"), ObjName("SqltoolA", "dbo", "Price")
    assert catalog.cascade_children(c, parent) == ["dbo.顧客_子"]
    assert catalog.cascade_children(c, plain) == []
    assert catalog.cascade_children(c, ObjName("SqltoolA", "dbo", "無い表")) is None
    assert catalog.cascade_children(c, None) is None  # ビューの裏の表が分からない
    assert catalog.cascade_children(c, ObjName("SqltoolB", "dbo", "顧客")) is None  # つないでいない DB
    cur.execute("ALTER TABLE dbo.顧客_子 NOCHECK CONSTRAINT ALL")  # 効いていない外部キーは連鎖しない
    assert catalog.cascade_children(c, parent) == []
    cur.execute("ALTER TABLE dbo.顧客_子 CHECK CONSTRAINT ALL")
    cur.execute("CREATE USER t_only WITHOUT LOGIN; GRANT SELECT, INSERT, DELETE ON dbo.顧客 TO t_only")
    for user in ("t_only", "sqltool_viewonly"):
        cur.execute(f"EXECUTE AS USER = '{user}'")
        try:  # 親の表が見えていても、子の表が見えなければ外部キーは見えない
            assert catalog.cascade_children(c, parent) is None, user
        finally:
            cur.execute("REVERT")


@pytest.mark.db
@pytest.mark.parametrize("action", ["CASCADE", "SET NULL"])
def test_swap_delete_with_cascade_child_is_error(run, dst_conn, action, tmp_path):
    c = dst_conn("SqltoolA")
    _cascade(c, action)
    out = run("顧客")
    assert out.status == "error"
    assert out.messages[-1][1] == ("SqltoolA.dbo.顧客：削除すると dbo.顧客_子 の行も消える（または NULL になる）ため"
                                   "入替しません")
    assert c.cursor().execute("SELECT 親 FROM dbo.顧客_子").fetchall()[0][0] == 1
    assert _count(c, "dbo.顧客") == 1 and _temps(c) == 0
    assert not (tmp_path / "backup").exists()
    c.cursor().execute("UPDATE dbo.顧客_子 SET 親 = NULL; DELETE FROM dbo.顧客")
    c.commit()
    assert run("顧客", delete=False).status == "ok"  # 追加だけなら消さないので流す


@pytest.mark.db
def test_swap_through_a_view_finds_the_cascade_of_its_table(run, dst_conn):
    c = dst_conn("SqltoolA")
    _cascade(c)
    c.cursor().execute("EXEC('CREATE VIEW dbo.v_顧客 AS SELECT * FROM dbo.顧客')")
    c.commit()
    out = run("v_顧客")
    assert out.status == "error" and "dbo.顧客_子 の行も消える" in out.messages[-1][1]
    assert _count(c, "dbo.顧客_子") == 1


@pytest.mark.db
def test_swap_unverified_cascade_stops_unless_checked(run, dst_server, dst_conn, monkeypatch):
    monkeypatch.setattr(catalog, "cascade_children", lambda conn, table: None)
    out = run("v_Memo")
    assert out.status == "error"
    assert "連鎖して消える表があるか、権限が無く確かめられないため入替しません" in out.messages[-1][1]
    assert "cascade_checked" in out.messages[-1][1]
    assert _count(dst_conn("SqltoolA"), "dbo.Memo") == 1
    assert run("v_Memo", delete=False).status == "ok"
    dst_server.cascade_checked = True
    out = run("v_Memo")
    assert out.status == "ok", out.messages
    assert ("INFO", "SqltoolA.dbo.v_Memo：連鎖して消える表の確認は、設定（cascade_checked）により省きました") in out.messages
    monkeypatch.setattr(catalog, "cascade_children", lambda conn, table: ["dbo.子"])
    assert run("v_Memo").status == "error"  # 見えている連鎖は、印があっても止める


@pytest.mark.db
def test_check_table_reports_cascade(check, dst_conn):
    _cascade(dst_conn("SqltoolA"))
    assert check("顧客", delete=False).status == "skip"
    out = check("顧客", delete=True)
    assert out.status == "error" and "dbo.顧客_子 の行も消える" in out.messages[-1][1]


@pytest.mark.db
def test_swap_locks_the_target_only_from_backup_to_commit(run, dst_conn, monkeypatch):
    other = dst_conn("SqltoolA")
    other.cursor().execute("SET LOCK_TIMEOUT 500")
    real, seen = transfer.run_bcp, []

    def try_insert(n):
        try:
            other.cursor().execute("INSERT INTO dbo.顧客 VALUES (?, N'他人')", n)
            return "通った"
        except pyodbc.Error:
            return "待たされた"
        finally:
            other.rollback()

    def fake(cmd, cancel):
        n = real(cmd, cancel)
        seen.append((cmd[2], try_insert(90 + len(seen))))
        return n

    monkeypatch.setattr(transfer, "run_bcp", fake)
    out = run("顧客")
    assert out.status == "ok", out.messages
    # 移行元を運ぶ間は、ほかの人も書ける。退避した後は、確定するまで書けない（書かれた行が退避に入らないまま消えるため）
    assert seen == [("out", "通った"), ("in", "通った"), ("out", "待たされた")]


@pytest.mark.db
def test_swap_commit_failure_says_unknown(run, monkeypatch):
    real = catalog.connect

    class Conn:
        """入替の確定（一時表を作った後の、2 回目の commit）だけ失敗する接続。"""
        def __init__(self, c):
            self.c, self.n = c, 0

        def __getattr__(self, name):
            return getattr(self.c, name)

        def commit(self):
            self.n += 1
            if self.n == 2:
                raise pyodbc.OperationalError("08S01", "[08S01] 切断")
            self.c.commit()

    monkeypatch.setattr(transfer.catalog, "connect",
                        lambda s, db, autocommit=False: real(s, db, autocommit) if autocommit else Conn(real(s, db)))
    out = run("Fee")
    assert out.status == "error"
    assert out.messages[-1][1].startswith(
        "SqltoolA.dbo.Fee：確定したかどうか分かりません。移行先の件数を確かめてください：")
    assert "ROLLBACK" not in out.messages[-1][1]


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
@pytest.mark.parametrize("how", ["行数が違う", "途中で失敗"])
def test_swap_bad_backup_is_removed(run, dst_conn, monkeypatch, tmp_path, how):
    # 途中までの退避を残すと、同じ実行の次の退避が _2 になり、壊れた方を正しい退避と取り違える
    real = transfer.run_bcp

    def fake(cmd, cancel):
        n = real(cmd, cancel)
        if "backup" not in cmd[3]:
            return n
        if how == "途中で失敗":
            raise transfer.BcpError("切断")
        return n - 1

    monkeypatch.setattr(transfer, "run_bcp", fake)
    out = run("Fee")
    assert out.status == "error"
    if how == "行数が違う":
        assert out.messages[-1][1] == "SqltoolA.dbo.Fee：運んだ行数が合いません（移行先 3 行・退避 2 行）"
    assert list((tmp_path / "backup").iterdir()) == []
    assert _count(dst_conn("SqltoolA"), "dbo.Fee") == 3


@pytest.mark.db
def test_swap_reports_the_cancel_even_if_the_backup_is_locked(run, monkeypatch, tmp_path):
    """途中までの退避を消せなくても、止まった本当の理由と、残ったファイルの場所を出す。"""
    real = transfer.run_bcp

    def cancel_backup(cmd, cancel):
        if "backup" not in cmd[3]:
            return real(cmd, cancel)
        raise transfer.Cancelled

    def locked(self, missing_ok=False):
        raise PermissionError(13, "使用中")

    monkeypatch.setattr(transfer, "run_bcp", cancel_backup)
    monkeypatch.setattr(Path, "unlink", locked)
    out = run("Fee")
    assert out.status == "error"
    assert out.messages[-1][1] == "SqltoolA.dbo.Fee：中止しました（ROLLBACK 済み）"
    warn = [text for level, text in out.messages if level == "WARN"]
    assert len(warn) == 1 and str(tmp_path / "backup") in warn[0]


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


@pytest.fixture
def blocked(dst_conn):
    """移行先の顧客を、ほかの人が触れないように持つ。試験が失敗しても固まらないよう、10 秒で必ず手放す。"""
    c = dst_conn("SqltoolA")
    release = threading.Timer(10, c.rollback)

    def hold():
        c.cursor().execute("SELECT COUNT(*) FROM dbo.顧客 WITH (TABLOCKX, HOLDLOCK)").fetchall()
        release.start()
    yield hold
    release.cancel()


def _stop_soon(cancel):
    threading.Timer(0.5, cancel.set).start()
    return time.monotonic()


@pytest.mark.db
@pytest.mark.parametrize("where", ["一時表を作る所", "移行先のロック"])
def test_swap_cancel_while_waiting_for_lock(run, blocked, dst_conn, monkeypatch, where):
    cancel, started = threading.Event(), []
    real = transfer.run_bcp

    def fake(cmd, ev):
        n = real(cmd, ev)
        if cmd[2] == "in":  # 運び終えてから、ほかの人がロックを取る
            blocked()
            started.append(_stop_soon(cancel))
        return n

    if where == "一時表を作る所":
        blocked()
        started.append(_stop_soon(cancel))
    else:
        monkeypatch.setattr(transfer, "run_bcp", fake)
    out = run("顧客", cancel=cancel)
    assert time.monotonic() - started[0] < 2
    assert out.status == "error" and "中止しました（ROLLBACK 済み）" in out.messages[-1][1]
    c = dst_conn("SqltoolA")
    assert _temps(c) == 0
    c.cursor().execute("SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED")  # ほかの人のロックがまだ残っている
    assert _count(c, "dbo.顧客") == 0


@pytest.mark.db
def test_check_table_cancel_while_waiting_for_lock(src_server, dst_server, src_conn, blocked):
    t, cancel = _target(src_conn, "顧客"), threading.Event()
    blocked()
    start = _stop_soon(cancel)
    out = transfer.check_table(src_server, dst_server, t, True, cancel)
    assert time.monotonic() - start < 2
    assert out.status == "error" and out.messages == [("ERROR", "SqltoolA.dbo.顧客：中止しました")]


def test_cancellable_stops_when_the_statement_had_already_finished():
    class Cur:
        def cancel(self):
            pass
    ev = threading.Event()
    with pytest.raises(transfer._Cancel):
        with transfer.cancellable(Cur(), ev):
            ev.set()  # 文が終わった直後に中止が立った。次の文（COMMIT など）へ進ませない


def test_cancellable_leaves_other_errors_alone():
    class Cur:
        def cancel(self):
            pytest.fail("中止していないのに呼ばれた")
    with pytest.raises(pyodbc.ProgrammingError):
        with transfer.cancellable(Cur(), threading.Event()):
            raise pyodbc.ProgrammingError("42000", "[42000] 別の誤り")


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
    assert calls == ["out", "in"]  # 移行先のロックと退避は、運び終えてから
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


def _alias_table(conn, base, column="dbo.PhoneNo"):
    cur = conn.cursor()
    if base:
        cur.execute(f"CREATE TYPE dbo.PhoneNo FROM {base} NOT NULL")
    cur.execute(f"CREATE TABLE dbo.Tel (Id int NOT NULL PRIMARY KEY, V {column} NOT NULL)")
    conn.commit()


@pytest.mark.db
def test_swap_alias_type_matches_its_base_type(run, src_conn, dst_conn):
    # 反映は別名の型を元の型に展開して作るので、入替も元の型で比べないと、反映した表へ入替できない
    _alias_table(src_conn("SqltoolA"), "nvarchar(20)")
    _alias_table(dst_conn("SqltoolA"), None, "nvarchar(20)")
    out = run("Tel")
    assert out.status == "ok", out.messages


@pytest.mark.db
def test_column_types_without_permission_on_the_alias(dst_conn):
    # 別名の型は、型の権限が無いと sys.types に出ない。列ごと落とすと、隣の列とずれて比べてしまう
    c = dst_conn("SqltoolA")
    _alias_table(c, "nvarchar(20)")
    cur = c.cursor()
    cur.execute("CREATE USER t_only WITHOUT LOGIN; GRANT SELECT ON dbo.Tel TO t_only; EXECUTE AS USER = 't_only'")
    try:
        got = transfer.column_types(cur, ObjName("SqltoolA", "dbo", "Tel"))
    finally:
        cur.execute("REVERT")
    assert [(n, ty) for n, ty, _ in got] == [("Id", "int"), ("V", "nvarchar(20)")]


@pytest.mark.db
def test_swap_same_alias_with_another_base_is_error(run, src_conn, dst_conn):
    _alias_table(src_conn("SqltoolA"), "decimal(20,4)")
    _alias_table(dst_conn("SqltoolA"), "decimal(10,2)")
    out = run("Tel")
    assert out.status == "error"
    assert out.messages[-1][1] == "SqltoolA.dbo.Tel：移行元と列の型が違うため入替しません（V：decimal(20,4) → decimal(10,2)）"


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
    def go(name, delete=False):
        return transfer.check_table(src_server, dst_server, _target(src_conn, name), delete, threading.Event())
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
