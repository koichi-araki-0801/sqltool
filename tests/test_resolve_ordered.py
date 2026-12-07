"""依存関係を読めないとき（sys.sql_expression_dependencies の SELECT が拒否されるなど）も止まらない。"""
import pyodbc

from sqltool import catalog, jobs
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
    ordered, errors = jobs.resolve_ordered(_Conns(), [], lambda k, m: logs.append((k, m)))
    assert [t.object_id for t in ordered] == [2, 1]
    assert errors == 0
    assert len(logs) == 1 and logs[0][0] == "WARN"
    assert "udb" in logs[0][1] and "入力の順" in logs[0][1] and "229" in logs[0][1]
