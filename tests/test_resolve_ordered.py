"""依存関係はスクリプト反映のときだけ読む。読めないとき（SELECT が拒否されるなど）も止まらない。"""
from pathlib import Path

import pyodbc

from sqltool import catalog, jobs, runner
from sqltool.config import Server
from sqltool.catalog import Target
from sqltool.names import parse_name


def _target(name: str, oid: int) -> Target:
    n = parse_name(name)
    return Target(src=n, dst=n, kind="プロシージャ", object_id=oid, rows=None, has_identity=False, has_trigger=False, columns=[])


class _Conns:
    def get(self, side, database):
        return object()


def test_dependency_read_denied_keeps_input_order_and_warns(monkeypatch):
    targets = [_target("udb.u02.b", 2), _target("udb.u02.a", 1)]
    monkeypatch.setattr(catalog, "resolve", lambda conn_for, rows: (targets, []))

    def denied(conn, ids):
        raise pyodbc.ProgrammingError("42000", "[42000] SELECT 権限がオブジェクト 'sql_expression_dependencies' で拒否されました。 (229)")
    monkeypatch.setattr(catalog, "load_dependencies", denied)
    logs = []
    ordered, errors = jobs.resolve_ordered(_Conns(), [], lambda k, m: logs.append((k, m)), order=True)
    assert [t.object_id for t in ordered] == [2, 1]
    assert errors == 0
    assert len(logs) == 1 and logs[0][0] == "WARN"
    assert "udb" in logs[0][1] and "入力の順" in logs[0][1] and "229" in logs[0][1]


def test_without_order_never_reads_dependencies(monkeypatch):
    targets = [_target("udb.u02.b", 2), _target("udb.u02.a", 1)]
    monkeypatch.setattr(catalog, "resolve", lambda conn_for, rows: (targets, []))

    def must_not_read(conn, ids):
        raise AssertionError("依存を読んだ")
    monkeypatch.setattr(catalog, "load_dependencies", must_not_read)
    logs = []
    ordered, errors = jobs.resolve_ordered(_Conns(), [], lambda k, m: logs.append((k, m)), order=False)
    assert [t.object_id for t in ordered] == [2, 1] and errors == 0 and logs == []


def _ops(apply: bool) -> runner.Ops:
    return runner.Ops(extract=True, apply=apply, swap=False, delete=False, dry_run=True)


def test_start_reads_dependencies_only_with_apply(monkeypatch):
    seen = []

    def fake_resolve(conns, rows, log, order):
        seen.append(order)
        return [], 0
    monkeypatch.setattr(jobs, "resolve_ordered", fake_resolve)
    rows = [["D.dbo.Fee", "", False]]
    for apply in (False, True):
        jobs.start(lambda *a: None, Server("S"), Server("T"), rows, _ops(apply), Path("."), 0, False,
                   lambda k, m: None, lambda *a: None, lambda: False)
    assert seen == [False, True]


def test_preview_does_not_read_dependencies(monkeypatch):
    seen = []

    def fake_resolve(conns, rows, log, order):
        seen.append(order)
        return [], 0
    monkeypatch.setattr(jobs, "resolve_ordered", fake_resolve)
    jobs.preview(lambda *a: None, Server("S"), Server("T"), [["D.dbo.Fee", "", False]], 0, lambda k, m: None)
    assert seen == [False]


def test_cycle_with_order_warns_and_keeps_input_order(monkeypatch):
    targets = [_target("D.dbo.b", 2), _target("D.dbo.a", 1)]
    monkeypatch.setattr(catalog, "resolve", lambda conn_for, rows: (targets, []))
    monkeypatch.setattr(catalog, "load_dependencies", lambda conn, ids: {("D", 1): {("D", 2)}, ("D", 2): {("D", 1)}})
    logs = []
    ordered, _ = jobs.resolve_ordered(_Conns(), [], lambda k, m: logs.append((k, m)), order=True)
    assert [t.object_id for t in ordered] == [2, 1]
    assert logs == [("WARN", jobs.CYCLE_WARN)]
