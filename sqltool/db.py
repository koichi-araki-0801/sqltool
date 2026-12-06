"""SQL Server への接続（Windows 認証だけ）。"""
import pyodbc

from sqltool.config import Server

DRIVERS = ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server", "SQL Server")


def pick_driver(available: list[str]) -> str:
    for d in DRIVERS:
        if d in available:
            return d
    raise RuntimeError("SQL Server の ODBC ドライバーが見つかりません")


def _brace(value: str) -> str:
    """ODBC の接続文字列の値を {} で囲む（} は }} にする）。; などで別のキーを足されないため。"""
    return "{" + value.replace("}", "}}") + "}"


def conn_str(server: Server, database: str, driver: str) -> str:
    parts = [f"DRIVER={{{driver}}}", f"SERVER={_brace(server.server)}", f"DATABASE={_brace(database)}", "Trusted_Connection=yes"]
    if driver == DRIVERS[0]:
        parts.append("Encrypt=yes")
        if server.trust_server_certificate:
            parts.append("TrustServerCertificate=yes")
    return ";".join(parts) + ";"


def connect(server: Server, database: str, autocommit: bool = False) -> pyodbc.Connection:
    """読むだけの接続は autocommit=True（トランザクションを開いたままにしない）。反映・入替の移行先は False。"""
    driver = pick_driver(pyodbc.drivers())
    return pyodbc.connect(conn_str(server, database, driver), autocommit=autocommit)
