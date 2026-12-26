import threading

import pytest

from sqltool import catalog, jobs, transfer
from sqltool.model import ObjName, Server, TargetRow
from sqltool.jobs import Ops, Step


def _t(kind="表", name="T", rows=1, identity=False, dst_kind=None,
       dst_identity=False, dst_trigger=False, dst=None):
    n = ObjName("D", "dbo", name)
    return catalog.Target(n, ObjName("D", "dbo", dst) if dst else n, kind, 1, rows if kind == "表" else None,
                          identity, ["a"], dst_kind, dst_identity=dst_identity, dst_trigger=dst_trigger)


def _ops(**kw):
    base = dict(extract=True, apply=True, swap=True, delete=True, dry_run=False)
    base.update(kw)
    return Ops(**base)


def test_plan_order_and_non_table_swap_warning():
    tbl, view, proc = _t(name="A"), _t("ビュー", "V", dst_kind="ビュー"), _t("プロシージャ", "P")
    steps, warns = jobs.plan_steps([tbl, view, proc], _ops(), Server("dst"))
    assert [(s.op, s.target.src.name) for s in steps] == [
        ("抽出", "A"), ("反映", "A"), ("入替", "A"), ("抽出", "V"), ("反映", "V"), ("入替", "V"),
        ("抽出", "P"), ("反映", "P")]
    assert warns == [("WARN", "D.dbo.P：プロシージャのため入替を飛ばします")]


def test_plan_view_to_table_skips_apply():
    v = _t("ビュー", "V", dst_kind="表")
    steps, warns = jobs.plan_steps([v], _ops(), Server("dst"))
    assert [(s.op, s.target.src.name) for s in steps] == [("抽出", "V"), ("入替", "V")]
    assert warns == [("WARN", "D.dbo.V：移行先が表のため反映を飛ばします")]
    # 入替を選ばないときは今のまま反映を流す（反映が「別の種類のオブジェクト」の ERROR を出す）
    steps, warns = jobs.plan_steps([v], _ops(swap=False), Server("dst"))
    assert [(s.op, s.target.src.name) for s in steps] == [("抽出", "V"), ("反映", "V")]
    assert warns == []


def test_plan_prod_dry_run_view_checks_only():
    a, b = _t("ビュー", "A", dst_kind="ビュー"), _t("ビュー", "B", dst_kind=None)
    steps, warns = jobs.plan_steps([a, b], _ops(extract=False, apply=False, dry_run=True),
                                     Server("prod", production=True))
    assert [(s.op, s.target.src.name) for s in steps] == [("確認", "A"), ("確認", "B")]
    assert warns == [
        ("WARN", "D.dbo.A：本番では移行先がビューの入替は dry-run で流しません（裏の表のトリガーを確かめられないため）"),
        ("WARN", "D.dbo.B：本番では移行先がビューの入替は dry-run で流しません（裏の表のトリガーを確かめられないため）")]


def test_plan_prod_dry_run_view_to_table_uses_table_flags():
    plain = _t("ビュー", "A", dst_kind="表")
    trig = _t("ビュー", "B", dst_kind="表", dst_trigger=True)
    steps, warns = jobs.plan_steps([plain, trig], _ops(extract=False, apply=False, dry_run=True),
                                     Server("prod", production=True))
    assert [(s.op, s.target.src.name) for s in steps] == [("入替", "A"), ("確認", "B")]
    assert len(warns) == 1 and "本番では IDENTITY・トリガーのある表の入替は dry-run で流しません" in warns[0][1]


def test_plan_view_skips_when_its_table_is_swapped_in_the_same_run():
    # 表とそのビューを同じ実行で入れ替えると、追加のときに同じ行が 2 回入る。ビューの方を飛ばす
    tbl = _t(name="T")
    v = _t("ビュー", "v_T", dst_kind="ビュー")
    v.dst_base = ObjName("D", "dbo", "t")  # 名前の大文字・小文字は区別しない
    to_tbl = _t("ビュー", "v_T2", dst_kind="表")
    to_tbl.dst = ObjName("D", "dbo", "T")
    other = _t("ビュー", "v_U", dst_kind="ビュー")
    other.dst_base = ObjName("D", "dbo", "U")
    twin = _t("ビュー", "v_U2", dst_kind="ビュー")
    twin.dst_base = ObjName("D", "dbo", "U")
    steps, warns = jobs.plan_steps([tbl, v, to_tbl, other, twin], _ops(extract=False, apply=False), Server("dev"))
    assert [(s.op, s.target.src.name) for s in steps] == [("入替", "T"), ("入替", "v_U")]
    assert warns == [
        ("WARN", "D.dbo.v_T：移行先の表 D.dbo.t を同じ実行で入れ替えるため、このビューの入替を飛ばします"),
        ("WARN", "D.dbo.v_T2：移行先の表 D.dbo.T を同じ実行で入れ替えるため、このビューの入替を飛ばします"),
        ("WARN", "D.dbo.v_U2：移行先の表 D.dbo.U を同じ実行で入れ替えるため、このビューの入替を飛ばします")]


def test_plan_prefix_views_now_swap():
    # 移行先に無いビュー（dst_kind=None）も入替の手順にする（無いことは入替のところで ERROR にする）
    v1, v2, tbl = _t("ビュー", "v_1"), _t("ビュー", "v_2"), _t(name="T")
    steps, warns = jobs.plan_steps([v1, v2, tbl], _ops(extract=False, apply=False), Server("dev"))
    assert [(s.op, s.target.src.name) for s in steps] == [("入替", "v_1"), ("入替", "v_2"), ("入替", "T")]
    assert warns == []


def test_plan_prod_dry_run_skips_identity_and_trigger():
    a = _t(name="A", dst_kind="表", dst_identity=True)
    b = _t(name="B", dst_kind="表", dst_trigger=True)
    c = _t(name="C", dst_kind="表")
    steps, warns = jobs.plan_steps([a, b, c], _ops(extract=False, apply=False, dry_run=True),
                                     Server("prod", production=True))
    # 本番の dry-run では、IDENTITY・トリガーのある表は入替の代わりに確認だけ行う
    assert [(s.op, s.target.src.name) for s in steps] == [("確認", "A"), ("確認", "B"), ("入替", "C")]
    assert len(warns) == 2
    assert all(w[0] == "WARN" and "本番では IDENTITY・トリガーのある表の入替は dry-run で流しません" in w[1]
               for w in warns)
    assert warns[0][1].startswith("D.dbo.A：本番では")


def test_plan_prod_not_dry_run_keeps_identity():
    steps, warns = jobs.plan_steps([_t(dst_kind="表", dst_identity=True)], _ops(extract=False, apply=False),
                                     Server("prod", production=True))
    assert len(steps) == 1 and warns == []


def test_plan_nonprod_identity_warning():
    steps, warns = jobs.plan_steps([_t(dst_kind="表", dst_identity=True)],
                                     _ops(extract=False, apply=False, dry_run=True), Server("dev"))
    assert len(steps) == 1
    assert warns == [("WARN", "D.dbo.T：dry-run でも IDENTITY の現在値は進みます")]


def test_plan_prod_dry_run_uses_dst_flags():
    # 印は移行先のものを見る。移行元の印は、移行先の実態とずれる
    prod = Server("prod", production=True)
    ops = _ops(extract=False, apply=False, dry_run=True)
    src_only = _t(name="A", identity=True, dst_kind="表")
    dst_only = _t(name="B", dst_kind="表", dst_trigger=True)
    steps, warns = jobs.plan_steps([src_only, dst_only], ops, prod)
    assert [(s.op, s.target.src.name) for s in steps] == [("入替", "A"), ("確認", "B")]
    assert len(warns) == 1
    # 移行先が無い・読めない表は、確認だけ。理由は確認と attach_dst_info が出すので、ここでは何も言わない
    # 表の行の移行先がビューのときも、確認が「移行先に表がありません」と出す
    for kind, trigger in ((None, False), ("ビュー", True)):
        steps, warns = jobs.plan_steps([_t(name="C", dst_kind=kind, dst_trigger=trigger)], ops, prod)
        assert [(s.op, s.target.src.name) for s in steps] == [("確認", "C")] and warns == []


@pytest.mark.parametrize("second", ["X", "x"])
def test_plan_same_dst_with_delete_skips_later(second):
    # 後の行の DELETE が先の行を消し、先の行の入替が無かったことになる
    a, b = _t(name="T1", dst="X", dst_kind="表"), _t(name="T2", dst=second, dst_kind="表")
    steps, warns = jobs.plan_steps([a, b], _ops(extract=False, apply=False), Server("dev"))
    assert [(s.op, s.target.src.name) for s in steps] == [("入替", "T1")]
    assert warns == [("WARN", f"D.dbo.T2：移行先 D.dbo.{second} を同じ実行で先に入れ替えるため、この行の入替を飛ばします")]


def test_plan_skipped_row_does_not_block_a_later_row():
    # X→X は同じ表なので飛ばす。何も入れていないので、後の Y→X は流す
    itself, other = _t(name="X", dst_kind="表"), _t(name="Y", dst="X", dst_kind="表")
    view = _t("ビュー", "v_Y", dst="v_X", dst_kind="ビュー")
    view.dst_base = ObjName("D", "dbo", "X")
    for later in (other, view):
        steps, warns = jobs.plan_steps([itself, later], _ops(extract=False, apply=False), Server("SRV"),
                                       src=Server("SRV"))
        assert [s.target.src.name for s in steps] == [later.src.name]
        assert warns == [("WARN", "D.dbo.X：移行元と移行先が同じ表です")]


def test_plan_same_dst_append_keeps_both():
    a, b = _t(name="T1", dst="X", dst_kind="表"), _t(name="T2", dst="X", dst_kind="表")
    steps, warns = jobs.plan_steps([a, b], _ops(extract=False, apply=False, delete=False), Server("dev"))
    assert [s.target.src.name for s in steps] == ["T1", "T2"] and warns == []


def test_plan_same_table_ignores_case():
    ops = _ops(extract=False, apply=False, delete=False)
    t = _t(name="Fee", dst="fee", dst_kind="表")
    steps, warns = jobs.plan_steps([t], ops, Server("SRV"), src=Server("srv"))
    assert steps == [] and warns == [("WARN", "D.dbo.fee：移行元と移行先が同じ表です")]
    # 移行元のビューが見せている表へ入れるのも、同じ表への入替
    v = _t("ビュー", "v_Fee", dst="Fee", dst_kind="表")
    v.src_base = ObjName("d", "dbo", "FEE")
    steps, warns = jobs.plan_steps([v], ops, Server("SRV"), src=Server("srv"))
    assert steps == [] and warns == [("WARN", "D.dbo.Fee：移行元と移行先が同じ表です")]
    assert len(jobs.plan_steps([v], ops, Server("SRV"), src=Server("other"))[0]) == 1


@pytest.mark.db
def test_attach_dst_info_reads_tables_too(src_server, dst_server, src_conn, dst_conn):
    c = dst_conn("SqltoolA")
    c.cursor().execute("EXEC('CREATE TRIGGER dbo.tr_Price ON dbo.Price AFTER DELETE AS BEGIN SET NOCOUNT ON; END')")
    c.commit()
    ts = _targets(src_conn, ["Price", "FeeX", "Fee", "v_Memo"])
    conns = jobs.Conns(catalog.connect, src_server, dst_server)
    try:
        jobs.attach_dst_info(conns, ts, lambda k, m: pytest.fail(m))
    finally:
        conns.close()
    assert [(t.dst_kind, t.dst_identity, t.dst_trigger) for t in ts] == [
        ("表", False, True), (None, False, False), ("表", True, False), ("ビュー", False, True)]
    assert ts[3].src_base == ObjName("SqltoolA", "dbo", "Memo") == ts[3].dst_base


def _targets(src_conn_for, names):
    rows = [TargetRow(f"SqltoolA.dbo.{n}", "", False) for n in names]
    ts, errs = catalog.resolve(src_conn_for, rows)
    assert not errs
    return ts


def _count(conn, table):
    return conn.cursor().execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


@pytest.mark.db
def test_run_continues_after_error(src_server, dst_server, src_conn, dst_conn, tmp_path):
    c = dst_conn("SqltoolA")
    c.cursor().execute("INSERT INTO dbo.Fee_Detail (DetailId, FeeId) VALUES (1, 1)")
    c.commit()
    ts = _targets(src_conn, ["Fee", "顧客"])
    ops = _ops(extract=False, apply=False)
    steps, _ = jobs.plan_steps(ts, ops, dst_server)
    logs, prog = [], []
    s = jobs.run(src_server, dst_server, steps, ops, tmp_path,
                   lambda k, m: logs.append((k, m)), lambda *a: prog.append(a), threading.Event())
    assert (s.ok, s.error, s.skip, s.total, s.cancelled) == (1, 1, 0, 2, False)
    assert _count(c, "dbo.顧客") == 3
    assert logs[0][1].startswith("出力先：")
    assert logs[-1][0] == "WARN" and logs[-1][1].startswith("完了：成功 1 ・失敗 1 ・飛ばし 0（全 2 手順）")
    assert prog[0][:2] == (0, 2) and prog[-1] == (2, 2, "")
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.db
def test_run_extract_apply_and_skip_swap_after_failed_apply(src_server, dst_server, src_conn, dst_conn, tmp_path):
    # Price は列が違うので反映は失敗し、入替は飛ばされる
    ts = _targets(src_conn, ["Price"])
    ops = _ops()
    steps, _ = jobs.plan_steps(ts, ops, dst_server)
    logs = []
    s = jobs.run(src_server, dst_server, steps, ops, tmp_path, lambda k, m: logs.append((k, m)),
                   lambda *a: None, threading.Event())
    assert s.error == 1 and s.skip == 1 and s.ok == 1  # 抽出 ok・反映 error・入替 skip
    assert any("反映に失敗したため入替を飛ばします" in m for _, m in logs)
    assert list(tmp_path.glob("*/extract/*.sql"))


@pytest.mark.db
def test_cancel_rolls_back_current_table(src_server, dst_server, src_conn, dst_conn, tmp_path, monkeypatch):
    ts = _targets(src_conn, ["Fee", "顧客"])
    ops = _ops(extract=False, apply=False)
    steps, _ = jobs.plan_steps(ts, ops, dst_server)
    cancel = threading.Event()
    real, calls = transfer.run_bcp, []

    def fake(cmd, ev):
        n = real(cmd, ev)
        calls.append(cmd)
        if len(calls) == 3:  # 1 つ目の表の退避の中
            ev.set()
            raise transfer.Cancelled()
        return n

    monkeypatch.setattr(transfer, "run_bcp", fake)
    logs = []
    s = jobs.run(src_server, dst_server, steps, ops, tmp_path, lambda k, m: logs.append((k, m)),
                   lambda *a: None, cancel)
    assert s.cancelled is True and s.total == 2
    assert (s.ok, s.error, s.skip) == (0, 1, 0)
    c = dst_conn("SqltoolA")
    assert _count(c, "dbo.Fee") == 3
    assert _count(c, "dbo.顧客") == 0
    n = c.cursor().execute("SELECT COUNT(*) FROM tempdb.sys.objects WHERE name LIKE '##swap[_]%'").fetchone()[0]
    assert n == 0
    assert logs[-1][0] == "WARN" and logs[-1][1].startswith("中止しました：")


def test_run_folder_collision_gets_suffix(tmp_path, monkeypatch):
    class Fixed:
        @staticmethod
        def now():
            import datetime
            return datetime.datetime(2026, 1, 2, 3, 4, 5)

    monkeypatch.setattr(jobs, "datetime", Fixed)
    logs = []
    for _ in range(2):
        s = jobs.run(Server("a"), Server("b"), [], _ops(), tmp_path, lambda k, m: logs.append((k, m)),
                       lambda *a: None, threading.Event())
        assert s.cancelled is False
    assert sorted(p.name for p in tmp_path.iterdir()) == ["20260102_030405", "20260102_030405_2"]
    assert logs[0][1].endswith("20260102_030405") and logs[2][1].endswith("20260102_030405_2")


def test_run_cancel_on_last_step_and_dry_kind_passthrough(tmp_path, monkeypatch):
    cancel = threading.Event()

    def fake_swap(*a, **k):
        cancel.set()
        return jobs.apply.Outcome("ok", [("DRY", "入替できます")])

    monkeypatch.setattr(jobs.transfer, "swap_table", fake_swap)
    logs = []
    s = jobs.run(Server("a"), Server("b"), [Step("入替", _t())], _ops(dry_run=True), tmp_path,
                   lambda k, m: logs.append((k, m)), lambda *a: None, cancel)
    assert s.cancelled is True and s.ok == 1
    assert ("DRY", "入替できます") in logs
    assert logs[-1][0] == "WARN" and logs[-1][1].startswith("中止しました：")


def test_plan_same_server_same_table_skips_swap():
    t, other = _t(name="A"), _t(name="B")
    other.dst = ObjName("D", "dbo", "B2")
    steps, warns = jobs.plan_steps([t, other], _ops(extract=False, apply=False), Server("SRV"),
                                     src=Server("srv"))
    assert [(s.op, s.target.src.name) for s in steps] == [("入替", "B")]
    assert warns == [("WARN", "D.dbo.A：移行元と移行先が同じ表です")]
    steps, _ = jobs.plan_steps([t], _ops(extract=False, apply=False), Server("SRV"), src=Server("other"))
    assert len(steps) == 1


def test_run_dispatches_check_step(tmp_path, monkeypatch):
    seen = []

    def fake_check(src, dst, t, delete, cancel):
        seen.append((src.server, dst.server, t.src.name, delete, cancel.is_set()))
        return jobs.apply.Outcome("skip", [("INFO", "確認だけ")])

    monkeypatch.setattr(jobs.transfer, "check_table", fake_check)
    logs = []
    s = jobs.run(Server("a"), Server("b"), [Step("確認", _t())], _ops(dry_run=True), tmp_path,
                   lambda k, m: logs.append((k, m)), lambda *a: None, threading.Event())
    assert seen == [("a", "b", "T", True, False)]
    assert (s.ok, s.error, s.skip) == (0, 0, 1)
    assert ("INFO", "確認だけ") in logs


def test_run_reports_unresolved_rows(tmp_path):
    logs = []
    jobs.run(Server("a"), Server("b"), [], _ops(), tmp_path, lambda k, m: logs.append((k, m)),
               lambda *a: None, threading.Event(), unresolved=2)
    assert logs[-1] == ("WARN", "完了：成功 0 ・失敗 0 ・飛ばし 0・解決できなかった行 2（全 0 手順）")


def test_run_src_connections_are_autocommit(tmp_path, monkeypatch):
    seen = []

    class Conn:
        def close(self):
            pass

    def fake_connect(server, database, autocommit=False):
        seen.append((server.server, autocommit))
        return Conn()

    monkeypatch.setattr(jobs.catalog, "connect", fake_connect)
    monkeypatch.setattr(jobs.apply, "apply_object", lambda *a: jobs.apply.Outcome("ok", []))
    jobs.run(Server("a"), Server("b"), [Step("反映", _t())], _ops(), tmp_path, lambda k, m: None,
               lambda *a: None, threading.Event())
    assert sorted(seen) == [("a", True), ("b", False)]
