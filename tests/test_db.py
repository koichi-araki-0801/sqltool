import pytest

from sqltool import catalog
from sqltool.model import Server


def test_pick_driver_order():
    assert catalog.pick_driver(["SQL Server", "ODBC Driver 17 for SQL Server"]) == "ODBC Driver 17 for SQL Server"
    assert catalog.pick_driver(["SQL Server", "ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server"]) == "ODBC Driver 18 for SQL Server"
    assert catalog.pick_driver(["SQL Server"]) == "SQL Server"


def test_pick_driver_none():
    with pytest.raises(RuntimeError, match="ODBC ドライバーが見つかりません"):
        catalog.pick_driver(["Other"])


def test_conn_str_driver18_trust():
    s = catalog.conn_str(Server("srv", trust_server_certificate=True), "D", "ODBC Driver 18 for SQL Server")
    assert "Trusted_Connection=yes" in s
    assert "Encrypt=yes" in s
    assert "TrustServerCertificate=yes" in s
    assert "SERVER={srv}" in s and "DATABASE={D}" in s


def test_conn_str_driver17_plain():
    s = catalog.conn_str(Server("srv", trust_server_certificate=True), "D", "ODBC Driver 17 for SQL Server")
    assert "Trusted_Connection=yes" in s
    assert "Encrypt" not in s and "TrustServerCertificate" not in s


def test_conn_str_escapes_values():
    s = catalog.conn_str(Server("x;Trusted_Connection=no;UID=sa"), "a}b", "ODBC Driver 17 for SQL Server")
    assert "SERVER={x;Trusted_Connection=no;UID=sa};" in s
    assert "DATABASE={a}}b};" in s
    assert s.count("Trusted_Connection=yes") == 1


@pytest.mark.db
def test_connect_both_instances(src_server, dst_server):
    for server in (src_server, dst_server):
        conn = catalog.connect(server, "SqltoolA")
        try:
            assert conn.autocommit is False
            assert conn.cursor().execute("SELECT DB_NAME()").fetchone()[0] == "SqltoolA"
        finally:
            conn.close()


@pytest.mark.db
def test_seed_counts(src_conn, dst_conn):
    s = src_conn("SqltoolA")
    d = dst_conn("SqltoolA")
    assert s.execute("SELECT COUNT(*) FROM dbo.Fee").fetchone()[0] == 10
    assert s.execute("SELECT COUNT(*) FROM dbo.顧客").fetchone()[0] == 3
    assert s.execute("SELECT COUNT(*) FROM dbo.Price").fetchone()[0] == 2
    assert d.execute("SELECT COUNT(*) FROM dbo.Fee").fetchone()[0] == 3
    assert dst_conn("SqltoolEmpty").execute("SELECT DB_NAME()").fetchone()[0] == "SqltoolEmpty"


def test_connect_passes_autocommit(monkeypatch):
    seen = []
    monkeypatch.setattr(catalog.pyodbc, "drivers", lambda: ["SQL Server"])
    monkeypatch.setattr(catalog.pyodbc, "connect", lambda s, autocommit: seen.append(autocommit) or object())
    catalog.connect(Server("x"), "D")
    catalog.connect(Server("x"), "D", autocommit=True)
    assert seen == [False, True]
