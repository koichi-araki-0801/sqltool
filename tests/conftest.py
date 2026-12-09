import os

# 試験で窓を出さない（Qt を読み込む前に）。offscreen は Qt の fonts フォルダを探すので、Windows の字を指す
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

import shutil
import subprocess
import tempfile
from pathlib import Path

import pyodbc
import pytest

from sqltool import catalog
from sqltool.model import Server

pyodbc.pooling = False  # 再作成前に接続が残らないようにする

SQL_DIR = Path(__file__).parent / "sql"
INSTANCES = {"src": "sqltool_src", "dst": "sqltool_dst"}


def _run(cmd: list[str], env=None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)


@pytest.fixture(scope="session")
def localdb():
    """sqltool_src / sqltool_dst を（無ければ）作って起動する。他のインスタンスには触らない。"""
    if not shutil.which("sqllocaldb") or not shutil.which("sqlcmd"):
        pytest.skip("sqllocaldb または sqlcmd が無いので db の試験を飛ばす")
    for name in INSTANCES.values():
        info = _run(["sqllocaldb", "info"]).stdout.split()
        if name not in info:
            r = _run(["sqllocaldb", "create", name, "-s"])
        else:
            r = _run(["sqllocaldb", "start", name])  # 起動済みなら何も起きない
        if r.returncode != 0:
            pytest.skip(f"LocalDB {name} を作れない・起動できない: {r.stdout}{r.stderr}")


def _seed(kind: str):
    # 2 つのインスタンスが同じ既定のフォルダに同名の mdf を作って衝突するので、インスタンスごとに分ける
    data_dir = Path(tempfile.gettempdir()) / "sqltool_localdb" / kind
    data_dir.mkdir(parents=True, exist_ok=True)
    r = _run(["sqlcmd", "-S", f"(localdb)\\sqltool_{kind}", "-i", str(SQL_DIR / f"seed_{kind}.sql"),
              "-b", "-I", "-f", "65001"], env={**os.environ, "SQLTOOL_DIR": str(data_dir)})
    assert r.returncode == 0, f"seed_{kind} 失敗: {r.stdout}{r.stderr}"


@pytest.fixture
def src_server(seeded):
    return Server("(localdb)\\sqltool_src")


@pytest.fixture
def dst_server(seeded):
    return Server("(localdb)\\sqltool_dst")


@pytest.fixture
def seeded(localdb):
    """各試験の前に両インスタンスの DB を作り直す。"""
    _seed("src")
    _seed("dst")


def _factory(server, request):
    conns = []

    def make(database: str):
        c = catalog.connect(server, database)
        conns.append(c)
        return c

    def close_all():
        for c in conns:
            try:
                c.close()
            except Exception:
                pass

    request.addfinalizer(close_all)
    return make


@pytest.fixture
def src_conn(src_server, request):
    return _factory(src_server, request)


@pytest.fixture
def dst_conn(dst_server, request):
    return _factory(dst_server, request)
