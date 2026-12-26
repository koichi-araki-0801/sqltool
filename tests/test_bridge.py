import itertools
import json
import threading

import pytest

from sqltool import apply, catalog, jobs, model
from sqltool.ui import Bridge
from sqltool.model import ObjName, TargetRow
from sqltool.jobs import Summary


class FakeConn:
    def __init__(self, server, database, autocommit=False):
        self.server, self.database, self.closed = server.server, database, False
        self.autocommit = autocommit

    def close(self):
        self.closed = True


_OIDS = itertools.count(100)


def _t(name, kind="表", rows=10, columns=("a",), oid=None, db="D", identity=False):
    n = ObjName(db, "dbo", name)
    return catalog.Target(n, n, kind, next(_OIDS) if oid is None else oid, rows if kind == "表" else None, identity,
                          list(columns))


@pytest.fixture
def cfg(tmp_path):
    p = tmp_path / "appconfig.json"
    p.write_text(json.dumps({
        "sources": [{"server": "SRC"}],
        "targets": [{"server": "DST"}, {"server": "PRD", "production": True}],
    }), encoding="utf-8")
    return p


@pytest.fixture
def conns():
    return []


@pytest.fixture
def bridge(cfg, tmp_path, conns):
    def connect(server, database, autocommit=False):
        c = FakeConn(server, database, autocommit)
        conns.append(c)
        return c
    return Bridge(cfg, tmp_path / "logs", tmp_path / "out", connect=connect)


@pytest.fixture
def logs(bridge):
    got = []
    bridge.log.connect(lambda k, m: got.append((k, m)))
    return got


@pytest.fixture
def stub_resolve(monkeypatch):
    """resolve が返す対象を差し替える。依存は無し。"""
    box = {"targets": [], "errors": [], "dst_info": {}, "counts": {}}
    monkeypatch.setattr(catalog, "resolve", lambda conn_for, rows, warn=None: (
        [conn_for(t.src.db) and t for t in box["targets"]], list(box["errors"])))
    monkeypatch.setattr(catalog, "load_dependencies", lambda conn, ids: {})

    def dst_info(conn, name):
        got = box["dst_info"].get(name.name, (None, False, False))
        if isinstance(got, Exception):
            raise got
        return got
    monkeypatch.setattr(catalog, "dst_info", dst_info)
    monkeypatch.setattr(catalog, "count_rows", lambda conn, name: box["counts"].get(name.name, 0))
    monkeypatch.setattr(catalog, "view_base", lambda conn, name: box.get("bases", {}).get(name.name))
    return box


@pytest.fixture
def stub_scripts(monkeypatch):
    """移行元・移行先の定義、権限、移行先の列を名前で差し替える。"""
    box = {"src": {}, "dst": {}, "perms": {}, "missing": [], "dst_cols": {}, "types_differ": set()}
    monkeypatch.setattr(catalog, "script_for", lambda conn, t: box["src"][t.src.name])
    monkeypatch.setattr(apply, "current_script", lambda conn, t: box["dst"].get(t.dst.name))
    monkeypatch.setattr(catalog, "permissions", lambda conn, t: box["perms"].get(t.src.name, []))
    monkeypatch.setattr(apply, "missing_principals", lambda conn, perms: list(box["missing"]) if perms else [])
    monkeypatch.setattr(jobs, "dst_columns", lambda conn, t: box["dst_cols"].get(t.dst.name, []))
    monkeypatch.setattr(jobs, "types_differ", lambda sconn, dconn, t: t.dst.name in box["types_differ"])

    def compare(sconn, dconn, t):
        diff = model.compare_text(box["src"][t.src.name], box["dst"].get(t.dst.name))
        return apply.Comparison(diff, diff == "違う")
    monkeypatch.setattr(apply, "compare", compare)
    return box


def _preview(qtbot, bridge, rows, src=0, dst=0, timeout=5000):
    with qtbot.waitSignal(bridge.previewReady, timeout=timeout) as blocker:
        assert bridge.preview(src, dst, rows) is True
    return blocker.args[0]


def test_bridge_preview_uses_catalog(qtbot, bridge, stub_resolve, stub_scripts, conns):
    stub_resolve["targets"] = [_t("v_New", "ビュー"), _t("usp_Same", "プロシージャ"), _t("Fee", rows=5)]
    stub_scripts["src"] = {"v_New": "CREATE VIEW v\nAS SELECT 1", "usp_Same": "P", "Fee": "CREATE TABLE Fee (\n a int\n)"}
    stub_scripts["dst"] = {"usp_Same": "P  \r\n", "Fee": "CREATE TABLE Fee (\n a bigint\n)"}
    stub_scripts["dst_cols"] = {"Fee": ["a"]}
    stub_resolve["counts"] = {"v_New": 4}
    res = _preview(qtbot, bridge, [["D.dbo.v_New", "", False], ["D.dbo.usp_Same", "", False], ["D.dbo.Fee", "", False]])
    assert res["ok"] is True and res["error"] == ""
    # 依存は無いので 表 → ビュー → プロシージャ の順
    assert [(i["dst"], i["kind"], i["rows"], i["diff"]) for i in res["items"]] == [
        ("DST : D.dbo.Fee", "表", 5, "違う"),
        ("DST : D.dbo.v_New", "ビュー", 4, "新規"),
        ("DST : D.dbo.usp_Same", "プロシージャ", -1, "同じ"),
    ]
    first = res["items"][0]
    assert first["src"] == "SRC : D.dbo.Fee"
    assert first["columnsDiffer"] is False
    assert first["missingPrincipals"] == [] and first["error"] == ""
    assert first["tableDiffers"] is True and first["identity"] is False
    assert res["items"][1]["tableDiffers"] is False  # 表でなければ立てない
    assert bridge.diffLines(1) == ["+ CREATE VIEW v", "+ AS SELECT 1"]
    assert bridge.diffLines(2) == ["  （差分はありません）"]
    assert "-  a bigint" in bridge.diffLines(0) and "+  a int" in bridge.diffLines(0)
    assert bridge.diffLines(9) == []
    assert conns and all(c.closed for c in conns)
    assert all(c.autocommit is True for c in conns)  # 対象の確認は読むだけ
    assert bridge.running is False


def test_bridge_preview_type_difference_and_identity(qtbot, bridge, stub_resolve, stub_scripts):
    stub_resolve["targets"] = [_t("Fee"), _t("Other", identity=True)]
    stub_resolve["dst_info"] = {"Fee": ("表", True, False), "Other": ("表", False, False)}  # 印は移行先のものを出す
    stub_scripts["src"] = {"Fee": "T", "Other": "O"}
    stub_scripts["dst"] = {"Fee": "T", "Other": "O"}
    stub_scripts["dst_cols"] = {"Fee": ["a"], "Other": ["a"]}
    stub_scripts["types_differ"] = {"Fee"}
    res = _preview(qtbot, bridge, [["D.dbo.Fee", "", False], ["D.dbo.Other", "", False]])
    fee, other = res["items"]
    assert fee["columnsDiffer"] is True and fee["identity"] is True and fee["tableDiffers"] is False
    assert other["columnsDiffer"] is False and other["identity"] is False


def test_bridge_preview_view_rows_counts_and_columns(qtbot, bridge, stub_resolve, stub_scripts):
    x, y = _t("v_X", "ビュー", columns=("a",)), _t("v_Y", "ビュー", identity=True)
    stub_resolve["targets"] = [x, y]
    stub_resolve["counts"] = {"v_X": 7, "v_Y": 2}
    stub_resolve["dst_info"] = {"v_X": ("表", True, False)}
    stub_scripts["src"] = {"v_X": "V", "v_Y": "W"}
    stub_scripts["dst"] = {"v_X": "CREATE TABLE v_X (a int, b int)"}
    stub_scripts["dst_cols"] = {"v_X": ["a", "b"]}
    res = _preview(qtbot, bridge, [["D.dbo.v_", "", True]])
    vx, vy = res["items"]
    assert (vx["rows"], vx["columnsDiffer"], vx["identity"]) == (7, True, True)
    assert (vy["rows"], vy["columnsDiffer"], vy["identity"]) == (2, False, True)  # 移行先に無ければ移行元の印


def test_bridge_preview_view_keeps_counts_when_definition_fails(qtbot, bridge, stub_resolve, stub_scripts, monkeypatch):
    stub_resolve["targets"] = [_t("v_X", "ビュー")]
    stub_resolve["counts"] = {"v_X": 5}
    stub_resolve["dst_info"] = {"v_X": ("ビュー", True, True)}

    def no_definition(conn, t):
        raise catalog.ScriptError("定義を読めません")
    monkeypatch.setattr(catalog, "script_for", no_definition)
    res = _preview(qtbot, bridge, [["D.dbo.v_X", "", False]])
    item = res["items"][0]
    assert item["error"] and item["rows"] == 5 and item["identity"] is True


def test_bridge_preview_reports_missing_principals_and_columns(qtbot, bridge, stub_resolve, stub_scripts):
    stub_resolve["targets"] = [_t("Fee", rows=500, columns=("a", "b")), _t("v_Fee", "ビュー")]
    stub_scripts["src"] = {"Fee": "T", "v_Fee": "V"}
    stub_scripts["dst"] = {"Fee": "T"}
    stub_scripts["dst_cols"] = {"Fee": ["a"]}
    stub_scripts["perms"] = {"v_Fee": [catalog.Permission("GRANT", "SELECT", "role_read", ())]}
    stub_scripts["missing"] = ["role_read"]
    res = _preview(qtbot, bridge, [["D.dbo.Fee", "", True]])
    fee, view = res["items"]
    assert fee["columnsDiffer"] is True and fee["missingPrincipals"] == []
    assert view["columnsDiffer"] is False
    assert view["missingPrincipals"] == ["role_read"]


def test_bridge_preview_new_table_has_no_column_diff(qtbot, bridge, stub_resolve, stub_scripts):
    stub_resolve["targets"] = [_t("Fee", columns=("a", "b"))]
    stub_scripts["src"] = {"Fee": "T"}
    res = _preview(qtbot, bridge, [["D.dbo.Fee", "", False]])
    assert res["items"][0]["diff"] == "新規" and res["items"][0]["columnsDiffer"] is False


def test_bridge_preview_object_error_is_item_level(qtbot, bridge, stub_resolve, stub_scripts, logs, monkeypatch):
    stub_resolve["targets"] = [_t("Bad", "ビュー"), _t("Good", "ビュー")]
    stub_scripts["src"] = {"Good": "G"}  # Bad は KeyError で落ちる
    res = _preview(qtbot, bridge, [["D.dbo.Bad", "", False], ["D.dbo.Good", "", False]])
    bad, good = res["items"]
    assert bad["error"] and good["error"] == "" and good["diff"] == "新規"
    assert set(bad) == set(good)  # 誤りの行も同じ項目を持つ
    assert any(k == "ERROR" and "D.dbo.Bad" in m for k, m in logs)


def test_bridge_preview_logs_validation_and_resolve_errors(qtbot, bridge, stub_resolve, stub_scripts, logs):
    stub_resolve["targets"] = [_t("v_A", "ビュー")]
    stub_resolve["errors"] = ["D.dbo.zz：移行元に見つかりません"]
    stub_scripts["src"] = {"v_A": "A"}
    res = _preview(qtbot, bridge, [["", "", False], ["nodot", "", False], ["D.dbo.v_A", "", False]])
    errors = [m for k, m in logs if k == "ERROR"]
    assert errors[0].startswith("2 行目：")  # 空の行は飛ばし、行の番号は表のまま
    assert "D.dbo.zz：移行元に見つかりません" in errors
    assert res["ok"] is True and len(res["items"]) == 1


def test_bridge_preview_all_rows_invalid_runs_nothing(qtbot, bridge, monkeypatch, logs):
    called = []
    monkeypatch.setattr(catalog, "resolve", lambda *a, **k: called.append(1))
    res = _preview(qtbot, bridge, [["nodot", "", False], ["", "x", False]])
    assert res["ok"] is False and res["items"] == [] and called == []
    assert [k for k, _ in logs].count("ERROR") == 2


def test_bridge_preview_does_not_read_dependencies(qtbot, bridge, stub_resolve, stub_scripts, logs, monkeypatch):
    # 依存は反映の順番にだけ使うので、対象の確認では読まない（循環でも警告は出ない）
    a, b = _t("v_A", "ビュー", oid=1), _t("v_B", "ビュー", oid=2)
    stub_resolve["targets"] = [a, b]
    stub_scripts["src"] = {"v_A": "A", "v_B": "B"}
    monkeypatch.setattr(catalog, "load_dependencies", lambda conn, ids: {("D", 1): {("D", 2)}, ("D", 2): {("D", 1)}})
    res = _preview(qtbot, bridge, [["D.dbo.v_", "", True]])
    assert [i["src"] for i in res["items"]] == ["SRC : D.dbo.v_A", "SRC : D.dbo.v_B"]
    assert not [m for k, m in logs if k == "WARN"]


def _start(bridge, rows=None, ops=None, dst=0, out=""):
    rows = rows or [["D.dbo.Fee", "", False]]
    ops = ops or {"extract": True, "apply": False, "swap": False, "delete": False, "dryRun": True}
    return bridge.start(0, dst, rows, ops, out)


def test_bridge_start_emits_progress_and_finished(qtbot, bridge, stub_resolve, monkeypatch, tmp_path, logs):
    stub_resolve["targets"] = [_t("Fee")]
    seen = {}

    def fake_run(cfg_src, cfg_dst, steps, ops, out_dir, log, progress, cancel, unresolved=0):
        seen.update(src=cfg_src.server, dst=cfg_dst.server, steps=[(s.op, s.target.src.name) for s in steps],
                    ops=ops, out=out_dir)
        progress(0, 1, "抽出 D.dbo.Fee")
        log("INFO", "D.dbo.Fee：抽出しました")
        progress(1, 1, "")
        return Summary(1, 0, 0, 1, False)

    monkeypatch.setattr(jobs, "run", fake_run)
    prog = []
    bridge.progress.connect(lambda d, t, c: prog.append((d, t, c)))
    with qtbot.waitSignal(bridge.finished, timeout=5000) as blocker:
        assert _start(bridge, out=str(tmp_path / "o")) is True
        assert bridge.running is True
    assert blocker.args == [1, 0, 0, 1, False]
    assert prog and prog[0] == (0, 1, "抽出 D.dbo.Fee")
    assert seen["steps"] == [("抽出", "Fee")] and seen["src"] == "SRC" and seen["dst"] == "DST"
    assert seen["ops"] == jobs.Ops(extract=True, apply=False, swap=False, delete=False, dry_run=True)
    assert str(seen["out"]) == str(tmp_path / "o")
    assert bridge.running is False
    text = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "logs").glob("*.log"))
    assert "[INFO] D.dbo.Fee：抽出しました" in text


def test_bridge_start_uses_default_out_when_blank(qtbot, bridge, stub_resolve, monkeypatch, tmp_path):
    stub_resolve["targets"] = [_t("Fee")]
    seen = {}
    monkeypatch.setattr(jobs, "run", lambda *a, **k: seen.setdefault("out", a[4]) and Summary(0, 0, 0, 0, False))
    with qtbot.waitSignal(bridge.finished, timeout=5000):
        _start(bridge, out="  ")
    assert str(seen["out"]) == str(tmp_path / "out")


def test_bridge_cancel_sets_event(qtbot, bridge, stub_resolve, monkeypatch):
    stub_resolve["targets"] = [_t("Fee")]
    entered = threading.Event()

    def fake_run(cfg_src, cfg_dst, steps, ops, out_dir, log, progress, cancel, unresolved=0):
        entered.set()
        assert cancel.wait(5)
        return Summary(0, 0, 0, 1, True)

    monkeypatch.setattr(jobs, "run", fake_run)
    with qtbot.waitSignal(bridge.finished, timeout=5000) as blocker:
        assert _start(bridge) is True
        assert entered.wait(5)
        bridge.cancel()
    assert blocker.args[-1] is True


def test_bridge_shutdown_cancels_and_joins(qtbot, bridge, stub_resolve, monkeypatch):
    stub_resolve["targets"] = [_t("Fee")]
    entered = threading.Event()

    def fake_run(cfg_src, cfg_dst, steps, ops, out_dir, log, progress, cancel, unresolved=0):
        entered.set()
        cancel.wait(5)
        return Summary(0, 0, 0, 1, True)

    monkeypatch.setattr(jobs, "run", fake_run)
    assert bridge.shutdown(1) is True  # 仕事が無ければすぐ返る
    assert _start(bridge) is True
    assert entered.wait(5)
    assert bridge.shutdown(5) is True
    assert not bridge._thread.is_alive()


def test_bridge_open_log_folder_uses_current_folder(bridge, tmp_path, monkeypatch):
    from PySide6.QtGui import QDesktopServices
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toLocalFile()))
    bridge._logfile._folder = tmp_path / "fallback"  # 書けずに替えたあと
    bridge.openLogFolder()
    assert opened and opened[0].rstrip("/").endswith("fallback")
    assert (tmp_path / "fallback").is_dir()


def test_bridge_start_runs_large_tables_without_asking(qtbot, bridge, stub_resolve, monkeypatch):
    # 大きい表の確かめ直しは廃止した。行数が多くても、そのまま流す
    stub_resolve["targets"] = [_t("Big", rows=10**9)]
    ran = []
    monkeypatch.setattr(jobs, "run", lambda *a, **k: ran.append(1) or Summary(1, 0, 0, 1, False))
    ops = {"extract": False, "apply": False, "swap": True, "delete": False, "dryRun": False}
    with qtbot.waitSignal(bridge.finished, timeout=5000):
        assert _start(bridge, ops=ops) is True
    assert ran == [1]
    assert not hasattr(bridge, "needsLargeConfirm")


def test_bridge_start_passes_unresolved_rows(qtbot, bridge, stub_resolve, monkeypatch, logs):
    stub_resolve["targets"] = [_t("Fee")]
    stub_resolve["errors"] = ["D.dbo.zz：移行元に見つかりません"]
    seen = {}
    monkeypatch.setattr(jobs, "run", lambda *a, **k: seen.update(k) or Summary(1, 0, 0, 1, False))
    with qtbot.waitSignal(bridge.finished, timeout=5000):
        assert _start(bridge, rows=[["D.dbo.Fee", "", False], ["nodot", "", False], ["", "", False],
                                    ["D.dbo.zz", "", False]]) is True
    assert seen["unresolved"] == 2  # 名前の誤り 1・見つからない 1。空の行は数えない


def test_bridge_start_passes_src_to_plan(qtbot, bridge, stub_resolve, monkeypatch):
    stub_resolve["targets"] = [_t("Fee")]
    seen = {}
    real = jobs.plan_steps
    monkeypatch.setattr(jobs, "plan_steps", lambda *a, **k: seen.update(k) or real(*a, **k))
    monkeypatch.setattr(jobs, "run", lambda *a, **k: Summary(0, 0, 0, 0, False))
    with qtbot.waitSignal(bridge.finished, timeout=5000):
        _start(bridge)
    assert seen["src"].server == "SRC"


def test_bridge_start_reads_dst_info(qtbot, bridge, stub_resolve, monkeypatch, logs):
    stub_resolve["targets"] = [_t("v_X", "ビュー"), _t("Fee")]
    stub_resolve["dst_info"] = {"v_X": ("表", False, False), "Fee": ("表", True, False)}
    seen = {}
    real = jobs.plan_steps
    monkeypatch.setattr(jobs, "plan_steps", lambda targets, *a, **k: seen.update(
        {t.src.name: (t.dst_kind, t.dst_identity) for t in targets}) or real(targets, *a, **k))
    monkeypatch.setattr(jobs, "run", lambda *a, **k: Summary(0, 0, 0, 0, False))
    ops = {"extract": False, "apply": True, "swap": True, "delete": False, "dryRun": True}
    with qtbot.waitSignal(bridge.finished, timeout=5000):
        assert _start(bridge, ops=ops) is True
    assert seen == {"v_X": ("表", False), "Fee": ("表", True)}  # 表の行も移行先を読む
    assert ("WARN", "D.dbo.v_X：移行先が表のため反映を飛ばします") in logs


def test_bridge_start_skips_view_over_a_swapped_table(qtbot, bridge, stub_resolve, monkeypatch, logs):
    stub_resolve["targets"] = [_t("Fee"), _t("v_Fee", "ビュー")]
    stub_resolve["dst_info"] = {"v_Fee": ("ビュー", True, True)}
    stub_resolve["bases"] = {"v_Fee": ObjName("D", "dbo", "Fee")}
    seen = []
    monkeypatch.setattr(jobs, "run", lambda src, dst, steps, *a, **k: seen.extend(
        (s.op, s.target.src.name) for s in steps) or Summary(0, 0, 0, 0, False))
    ops = {"extract": False, "apply": False, "swap": True, "delete": False, "dryRun": True}
    with qtbot.waitSignal(bridge.finished, timeout=5000):
        assert _start(bridge, ops=ops) is True
    assert seen == [("入替", "Fee")]
    assert ("WARN", "D.dbo.v_Fee：移行先の表 D.dbo.Fee を同じ実行で入れ替えるため、このビューの入替を飛ばします") in logs


def test_bridge_start_keeps_going_when_dst_info_fails(qtbot, bridge, stub_resolve, monkeypatch, logs):
    import pyodbc
    v = _t("v_X", "ビュー")
    stub_resolve["targets"] = [v]
    stub_resolve["dst_info"] = {"v_X": pyodbc.Error("42000", "[42000] 読めません")}
    ran = []
    monkeypatch.setattr(jobs, "run", lambda *a, **k: ran.append(1) or Summary(0, 0, 0, 0, False))
    ops = {"extract": False, "apply": False, "swap": True, "delete": False, "dryRun": True}
    with qtbot.waitSignal(bridge.finished, timeout=5000):
        assert _start(bridge, ops=ops) is True
    assert ran == [1]
    assert ("WARN", "D.dbo.v_X：移行先を読めません：[42000] 読めません") in logs
    assert v.dst_kind is None


def test_bridge_rejects_second_job_while_running(qtbot, bridge, stub_resolve, monkeypatch, logs):
    stub_resolve["targets"] = [_t("Fee")]
    gate = threading.Event()
    monkeypatch.setattr(jobs, "run", lambda *a, **k: gate.wait(5) and Summary(0, 0, 0, 0, False))
    with qtbot.waitSignal(bridge.finished, timeout=5000):
        assert _start(bridge) is True
        assert _start(bridge) is False
        assert bridge.preview(0, 0, [["D.dbo.Fee", "", False]]) is False
        gate.set()
    assert logs.count(("WARN", "処理中です")) == 2


def test_bridge_start_rejects_bad_server_index(bridge, logs):
    assert _start(bridge, dst=5) is False
    assert bridge.running is False
    assert logs and logs[-1][0] == "ERROR"


def test_bridge_config_error_disables(tmp_path):
    p = tmp_path / "appconfig.json"
    p.write_text("{ broken", encoding="utf-8")
    b = Bridge(p, tmp_path / "logs", tmp_path / "out")
    assert b.configError
    assert b.sources == [] and b.targets == []
    got = []
    b.log.connect(lambda k, m: got.append((k, m)))
    assert b.start(0, 0, [["D.dbo.T", "", False]], {"extract": True}, "") is False
    assert b.preview(0, 0, [["D.dbo.T", "", False]]) is False
    assert got and got[-1] == ("ERROR", b.configError)


def test_bridge_exposes_servers_and_default_out(bridge, tmp_path):
    assert bridge.configError == ""
    assert bridge.sources == [{"server": "SRC", "production": False}]
    assert bridge.targets[1] == {"server": "PRD", "production": True}
    assert bridge.defaultOut == str(tmp_path / "out")


def test_bridge_write_log_goes_to_file_and_signal(bridge, logs, tmp_path):
    bridge.writeLog("INFO", "起動しました")
    assert logs == [("INFO", "起動しました")]
    text = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "logs").glob("*.log"))
    assert "[INFO] 起動しました" in text


def test_bridge_excel_round_trip(bridge, tmp_path):
    from PySide6.QtCore import QUrl
    url = QUrl.fromLocalFile(str(tmp_path / "t.xlsx"))
    assert bridge.saveExcel(url, [["A.dbo.x", "", True], ["[A].[dbo].[y]", "B.dbo.y", False]]) == {
        "ok": True, "name": "t.xlsx", "error": ""}
    got = bridge.loadExcel(url)
    assert got["ok"] is True and got["name"] == "t.xlsx"
    assert got["rows"] == [["A.dbo.x", "", True], ["[A].[dbo].[y]", "B.dbo.y", False]]
    bad = bridge.loadExcel(QUrl.fromLocalFile(str(tmp_path / "none.xlsx")))
    assert bad["ok"] is False and bad["error"]


def test_bridge_save_excel_without_rows_writes_header_only(bridge, tmp_path):
    from PySide6.QtCore import QUrl
    url = QUrl.fromLocalFile(str(tmp_path / "e.xlsx"))
    assert bridge.saveExcel(url, [["", "", False]])["ok"] is True  # 空の行だけの表
    assert bridge.loadExcel(url)["rows"] == []
    tpl = QUrl.fromLocalFile(str(tmp_path / "t.xlsx"))
    assert bridge.saveTemplate(tpl) == {"ok": True, "name": "t.xlsx", "error": ""}
    assert bridge.loadExcel(tpl)["rows"] == [["TrustDB.dbo.usp_Fee", "", False]]


@pytest.mark.db
def test_bridge_preview_against_localdb(qtbot, src_server, dst_server, tmp_path):
    p = tmp_path / "appconfig.json"
    p.write_text(json.dumps({"sources": [{"server": src_server.server}],
                             "targets": [{"server": dst_server.server}]}), encoding="utf-8")
    b = Bridge(p, tmp_path / "logs", tmp_path / "out")
    res = _preview(qtbot, b, [["SqltoolA.dbo.v_Fee", "", False]])
    assert res["ok"] is True
    (item,) = res["items"]
    assert item["kind"] == "ビュー" and item["diff"] == "新規" and item["error"] == ""
    assert b.diffLines(0)[0].startswith("+ ")


@pytest.mark.db
def test_bridge_start_dry_run_against_localdb(qtbot, src_server, dst_server, tmp_path):
    p = tmp_path / "appconfig.json"
    p.write_text(json.dumps({"sources": [{"server": src_server.server}],
                             "targets": [{"server": dst_server.server}]}), encoding="utf-8")
    b = Bridge(p, tmp_path / "logs", tmp_path / "out")
    ops = {"extract": True, "apply": True, "swap": False, "delete": False, "dryRun": True}
    with qtbot.waitSignal(b.finished, timeout=60000) as blocker:
        assert b.start(0, 0, [["SqltoolA.dbo.v_Fee", "", False]], ops, "") is True
    ok, error, skip, total, cancelled = blocker.args
    assert (error, total, cancelled) == (0, 2, False) and ok + skip == 2
    assert list((tmp_path / "out").glob("*/extract/SqltoolA.dbo.v_Fee.sql"))
    assert list((tmp_path / "logs").glob("*.log"))


def _localdb_bridge(tmp_path, src_server, dst_server):
    p = tmp_path / "appconfig.json"
    p.write_text(json.dumps({"sources": [{"server": src_server.server}],
                             "targets": [{"server": dst_server.server}]}), encoding="utf-8")
    return Bridge(p, tmp_path / "logs", tmp_path / "out")


@pytest.mark.db
def test_preview_agrees_with_apply_against_localdb(qtbot, src_server, dst_server, src_conn, dst_conn, tmp_path):
    s = src_conn("SqltoolA")
    s.cursor().execute("CREATE VIEW dbo.v_Crlf AS\r\nSELECT FeeId FROM dbo.Fee\r\n")  # 定義が CRLF で終わる
    s.commit()
    rows = [["SqltoolA.dbo.v_Crlf", "", False], ["SqltoolA.dbo.v_Fee", "", False]]
    ts, _ = catalog.resolve(src_conn, [TargetRow(r[0]) for r in rows])
    for t in ts:
        assert apply.apply_object(src_conn("SqltoolA"), dst_conn("SqltoolA"), t, tmp_path, False).status == "ok"
    d = dst_conn("SqltoolA")
    d.cursor().execute("GRANT SELECT ON dbo.v_Fee TO guest")  # 移行先にだけある権限
    d.commit()
    b = _localdb_bridge(tmp_path, src_server, dst_server)
    res = _preview(qtbot, b, rows)
    assert [(i["dst"].split(" : ")[1], i["diff"]) for i in res["items"]] == [
        ("SqltoolA.dbo.v_Crlf", "同じ"), ("SqltoolA.dbo.v_Fee", "同じ")]


@pytest.mark.db
def test_preview_table_checks_against_localdb(qtbot, src_server, dst_server, dst_conn, tmp_path):
    d = dst_conn("SqltoolA")
    d.cursor().execute("ALTER TABLE dbo.顧客 ALTER COLUMN 氏名 nvarchar(80) NOT NULL")
    d.commit()
    b = _localdb_bridge(tmp_path, src_server, dst_server)
    res = _preview(qtbot, b, [["SqltoolA.dbo.顧客", "", False], ["SqltoolA.dbo.Fee", "", False],
                              ["SqltoolA.dbo.Price", "", False]], timeout=60000)  # LocalDB に実際につなぐので長めに待つ
    by = {i["dst"].split(" : ")[1]: i for i in res["items"]}
    assert by["SqltoolA.dbo.顧客"]["columnsDiffer"] is True  # 型だけが違う
    assert by["SqltoolA.dbo.顧客"]["tableDiffers"] is True
    assert by["SqltoolA.dbo.Fee"]["columnsDiffer"] is False and by["SqltoolA.dbo.Fee"]["identity"] is True
    assert by["SqltoolA.dbo.Fee"]["tableDiffers"] is False
    assert by["SqltoolA.dbo.Price"]["columnsDiffer"] is True and by["SqltoolA.dbo.Price"]["tableDiffers"] is True
