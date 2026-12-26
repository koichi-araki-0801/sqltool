import pyodbc
import pytest

from sqltool import catalog
from sqltool.catalog import Target
from sqltool.model import ObjName, TargetRow, parse_name


def _t(name, kind, oid, db="D"):
    n = ObjName(db, "dbo", name)
    return Target(n, n, kind, oid, None, False, False, [])


def _k(t):
    return (t.src.db, t.object_id)


def test_order_simple():
    usp = _t("usp", "プロシージャ", 1)
    v = _t("v", "ビュー", 2)
    tb = _t("t", "表", 3)
    fn = _t("fn", "関数", 4)
    deps = {_k(usp): {_k(v), _k(fn)}, _k(v): {_k(tb)}}
    out, cyc = catalog.order_by_dependencies([usp, v, tb, fn], deps)
    assert [t.src.name for t in out] == ["t", "fn", "v", "usp"]
    assert cyc is False


def test_order_cycle_keeps_input():
    a = _t("a", "ビュー", 1)
    b = _t("b", "ビュー", 2)
    out, cyc = catalog.order_by_dependencies([b, a], {_k(a): {_k(b)}, _k(b): {_k(a)}})
    assert out == [b, a]
    assert cyc is True


def test_order_same_object_id_in_different_dbs():
    a = _t("a", "表", 1, db="X")
    b = _t("b", "ビュー", 1, db="Y")
    out, cyc = catalog.order_by_dependencies([b, a], {("Y", 1): {("X", 1)}})
    assert [t.src.name for t in out] == ["a", "b"] and not cyc


@pytest.mark.db
def test_resolve_kinds_rows_flags(src_conn):
    targets, errors = catalog.resolve(src_conn, [
        TargetRow("SqltoolA.dbo.Fee"), TargetRow("SqltoolA.dbo.Log_T"),
        TargetRow("SqltoolA.dbo.v_Fee"), TargetRow("SqltoolA.dbo.usp_Fee"),
        TargetRow("SqltoolA.dbo.fn_Rate"), TargetRow("SqltoolA.dbo.tr_Log_T"),
    ])
    assert errors == []
    by = {t.src.name: t for t in targets}
    fee = by["Fee"]
    assert (fee.kind, fee.rows, fee.has_identity, fee.has_trigger) == ("表", 10, True, False)
    assert fee.columns == ["FeeId", "Amount", "Note"]
    assert by["Log_T"].has_trigger is True and by["Log_T"].has_identity is False
    assert by["v_Fee"].kind == "ビュー" and by["v_Fee"].rows is None and by["v_Fee"].columns == ["FeeId", "Amount"]
    assert by["usp_Fee"].kind == "プロシージャ"
    assert by["fn_Rate"].kind == "関数"
    assert by["tr_Log_T"].kind == "トリガー"
    assert [t.src.name for t in targets][:2] == ["Fee", "Log_T"]


@pytest.mark.db
def test_prefix_escapes_wildcards(src_conn):
    targets, errors = catalog.resolve(src_conn, [TargetRow("SqltoolA.dbo.Fee_", prefix=True)])
    assert errors == []
    assert [t.src.name for t in targets] == ["Fee_Detail"]


@pytest.mark.db
def test_dst_defaults_to_src(src_conn):
    targets, _ = catalog.resolve(src_conn, [
        TargetRow("SqltoolA.dbo.Fee"),
        TargetRow("SqltoolA.dbo.Price", "SqltoolB.dbo.Price2"),
        TargetRow("SqltoolA.dbo.Fee_", "SqltoolB.dbo.Ignored", prefix=True),
    ])
    by = {t.src.name: t for t in targets}
    assert by["Fee"].dst == by["Fee"].src
    assert by["Price"].dst == parse_name("SqltoolB.dbo.Price2")
    assert by["Fee_Detail"].dst == by["Fee_Detail"].src


@pytest.mark.db
def test_not_found_message(src_conn):
    targets, errors = catalog.resolve(src_conn, [
        TargetRow("SqltoolA.dbo.Nope"), TargetRow("SqltoolA.dbo.Nope_", prefix=True),
    ])
    assert targets == []
    assert errors == ["SqltoolA.dbo.Nope：移行元に見つかりません", "SqltoolA.dbo.Nope_：移行元に見つかりません"]


@pytest.mark.db
def test_duplicates_keep_first_and_unsupported(src_conn):
    warns = []
    targets, errors = catalog.resolve(src_conn, [
        TargetRow("SqltoolA.dbo.Fee_", prefix=True), TargetRow("SqltoolA.dbo.fee_detail", "sqltoola.dbo.Fee_Detail"),
        TargetRow("SqltoolA.dbo.PK_Fee"),
    ], warns.append)
    assert [t.src.name for t in targets] == ["Fee_Detail"]
    assert targets[0].dst == targets[0].src
    assert errors == ["SqltoolA.dbo.PK_Fee：対応していない種類です（PK）"]
    assert warns == ["SqltoolA.dbo.Fee_Detail：同じ行が 2 つあるため、後の行を使いません"]


@pytest.mark.db
def test_duplicate_source_with_two_targets_is_error(src_conn):
    # どちらの移行先が正しいか分からないので、先の行も流さない。3 つ目があっても誤りは 1 件
    warns = []
    targets, errors = catalog.resolve(src_conn, [
        TargetRow("SqltoolA.dbo.Fee_", prefix=True), TargetRow("SqltoolA.dbo.Fee_Detail", "SqltoolB.dbo.X"),
        TargetRow("SqltoolA.dbo.Fee_Detail", "SqltoolB.dbo.Y"), TargetRow("SqltoolA.dbo.Price"),
    ], warns.append)
    assert [t.src.name for t in targets] == ["Price"]
    assert errors == ["SqltoolA.dbo.Fee_Detail：移行先の違う行が 2 つあります"]
    assert warns == []


@pytest.mark.db
def test_japanese_and_multi_db(src_conn):
    targets, errors = catalog.resolve(src_conn, [TargetRow("SqltoolA.dbo.顧客"), TargetRow("SqltoolB.dbo.Item")])
    assert errors == [] and [t.src.name for t in targets] == ["顧客", "Item"]
    assert targets[0].rows == 3


@pytest.mark.db
def test_load_dependencies_and_order(src_conn):
    targets, _ = catalog.resolve(src_conn, [
        TargetRow("SqltoolA.dbo.usp_Fee"), TargetRow("SqltoolA.dbo.v_Fee"),
        TargetRow("SqltoolA.dbo.fn_Rate"), TargetRow("SqltoolA.dbo.Fee"),
    ])
    deps = catalog.load_dependencies(src_conn("SqltoolA"), [t.object_id for t in targets])
    by = {t.src.name: t for t in targets}
    assert deps[_k(by["usp_Fee"])] == {_k(by["v_Fee"]), _k(by["fn_Rate"])}
    assert deps[_k(by["v_Fee"])] == {_k(by["Fee"])}
    out, cyc = catalog.order_by_dependencies(targets, deps)
    assert [t.src.name for t in out] == ["Fee", "fn_Rate", "v_Fee", "usp_Fee"] and not cyc


class _Cur:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, *args):
        self.sql = sql
        if (self.conn.fail_on and self.conn.fail_on in sql
                and (self.conn.fail_ids is None or (args and args[0] in self.conn.fail_ids))):
            raise pyodbc.Error("42000", "[42000] 読めません")
        return self

    def fetchall(self):
        if "FROM sys.objects" in self.sql:
            return list(self.conn.rows)
        return [("a",)]


class _Conn:
    def __init__(self, rows=(), fail_on=None, fail_ids=None):
        self.rows, self.fail_on, self.fail_ids = rows, fail_on, fail_ids

    def cursor(self):
        return _Cur(self)


def test_resolve_connect_failure_keeps_driver_message():
    def conn_for(db):
        raise pyodbc.Error("08001", "[08001] サーバーが見つかりません")
    targets, errors = catalog.resolve(conn_for, [TargetRow("D.dbo.T")])
    assert targets == []
    assert errors == ["D.dbo.T：移行元に接続できません：[08001] サーバーが見つかりません"]


def test_resolve_query_failure_is_not_a_connect_failure():
    conn = _Conn(fail_on="FROM sys.objects")
    targets, errors = catalog.resolve(lambda db: conn, [TargetRow("D.dbo.T")])
    assert targets == []
    assert errors == ["D.dbo.T：移行元のカタログを読めません：[42000] 読めません"]


def test_resolve_one_object_failure_does_not_abort():
    rows = [("D", "dbo", "T1", "U ", 1, 5, 0, 0), ("D", "dbo", "V1", "V ", 2, None, 0, 0)]
    conn = _Conn(rows=rows, fail_on="ORDER BY column_id", fail_ids={1})  # 表 T1 の列を読むところだけ失敗
    targets, errors = catalog.resolve(lambda db: conn, [TargetRow("D.dbo.X", prefix=True)])
    assert [t.src.name for t in targets] == ["V1"]
    assert targets[0].columns == ["a"]  # ビューも列を読む
    assert errors == ["D.dbo.T1：移行元のカタログを読めません：[42000] 読めません"]


@pytest.mark.db
def test_resolve_view_has_columns(src_conn):
    targets, errors = catalog.resolve(src_conn, [TargetRow("SqltoolA.dbo.v_Memo")])
    assert errors == []
    assert targets[0].kind == "ビュー" and targets[0].columns == ["MemoId", "Body", "BodyLen", "Ver"]
    assert targets[0].dst_kind is None


@pytest.mark.db
def test_dst_info_kinds_and_flags(dst_conn):
    c = dst_conn("SqltoolA")
    assert catalog.dst_info(c, parse_name("SqltoolA.dbo.v_FeeAll")) == ("ビュー", True, True)
    assert catalog.dst_info(c, parse_name("SqltoolA.dbo.Log_T")) == ("表", False, True)
    assert catalog.dst_info(c, parse_name("SqltoolA.dbo.Fee")) == ("表", True, False)
    assert catalog.dst_info(c, parse_name("SqltoolA.dbo.nosuch")) == (None, False, False)


@pytest.mark.db
def test_count_rows_on_view(src_conn):
    assert catalog.count_rows(src_conn("SqltoolA"), parse_name("SqltoolA.dbo.v_Memo")) == 3


@pytest.mark.db
def test_view_base_finds_the_one_table(dst_conn):
    c = dst_conn("SqltoolA")
    assert catalog.view_base(c, parse_name("SqltoolA.dbo.v_Memo")) == ObjName("SqltoolA", "dbo", "Memo")
    cur = c.cursor()
    cur.execute("EXECUTE AS USER = 'sqltool_viewonly'")  # ビューにだけ権限があっても引ける
    try:
        assert catalog.view_base(c, parse_name("SqltoolA.dbo.v_FeeAll")) == ObjName("SqltoolA", "dbo", "Fee")
    finally:
        cur.execute("REVERT")
