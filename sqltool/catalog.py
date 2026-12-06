"""対象の行をカタログのオブジェクトに解決し、依存の順に並べる。"""
from collections.abc import Callable
from dataclasses import dataclass

import pyodbc

from sqltool.names import ObjName, like_prefix, parse_name
from sqltool.rows import TargetRow

Kind = str  # "表"・"ビュー"・"プロシージャ"・"関数"・"トリガー"

KINDS = {"U": "表", "V": "ビュー", "P": "プロシージャ", "FN": "関数", "IF": "関数", "TF": "関数", "TR": "トリガー"}
_RANK = {"表": 0, "関数": 1, "ビュー": 2, "プロシージャ": 3, "トリガー": 4}

# (db 名, object_id)。object_id は DB ごとに振られるので DB 名と組にする。
Key = tuple[str, int]


@dataclass
class Target:
    src: ObjName
    dst: ObjName
    kind: Kind
    object_id: int
    rows: int | None
    has_identity: bool
    has_trigger: bool
    columns: list[str]


_SELECT = """
SELECT DB_NAME(), s.name, o.name, o.type, o.object_id,
  CASE WHEN o.type = 'U' THEN (SELECT SUM(p.rows) FROM sys.partitions p
                               WHERE p.object_id = o.object_id AND p.index_id IN (0, 1)) END,
  CASE WHEN EXISTS (SELECT 1 FROM sys.columns c WHERE c.object_id = o.object_id AND c.is_identity = 1)
       THEN 1 ELSE 0 END,
  CASE WHEN EXISTS (SELECT 1 FROM sys.triggers t WHERE t.parent_id = o.object_id)
       THEN 1 ELSE 0 END
FROM sys.objects o JOIN sys.schemas s ON s.schema_id = o.schema_id
WHERE o.is_ms_shipped = 0 AND s.name = ? AND o.name {cmp}
"""


def _columns(conn, object_id: int) -> list[str]:
    cur = conn.cursor()
    cur.execute("SELECT name FROM sys.columns WHERE object_id = ? ORDER BY column_id", object_id)
    return [r[0] for r in cur.fetchall()]


def _build(conn, r) -> Target:
    db, schema, name, typ, oid, rows, ident, trig = r
    kind = KINDS[typ.strip()]
    n = ObjName(db, schema, name)
    return Target(n, n, kind, oid, int(rows or 0) if kind == "表" else None,
                  bool(ident), bool(trig), _columns(conn, oid) if kind == "表" else [])


def _driver_message(e: Exception) -> str:
    """pyodbc の例外は (SQLSTATE, 本文)。本文だけを出す。"""
    if isinstance(e, pyodbc.Error) and len(e.args) >= 2 and isinstance(e.args[1], str):
        return e.args[1]
    return str(e)


def resolve(src_conn_for: Callable[[str], pyodbc.Connection],
            rows: list[TargetRow]) -> tuple[list[Target], list[str]]:
    conns: dict[str, pyodbc.Connection] = {}
    targets: list[Target] = []
    errors: list[str] = []
    seen: set[Key] = set()
    for row in rows:
        src = parse_name(row.src)
        try:
            if src.db not in conns:
                conns[src.db] = src_conn_for(src.db)
        except Exception as e:  # noqa: BLE001 - ドライバーが無いなども、その行の誤りにする
            errors.append(f"{src.display()}：移行元に接続できません：{_driver_message(e)}")
            continue
        conn = conns[src.db]
        try:
            cur = conn.cursor()
            if row.prefix:
                cur.execute(_SELECT.format(cmp="LIKE ?") + " ORDER BY o.name", src.schema, like_prefix(src.name))
            else:
                cur.execute(_SELECT.format(cmp="= ?"), src.schema, src.name)
            found = cur.fetchall()
        except pyodbc.Error as e:
            errors.append(f"{src.display()}：移行元のカタログを読めません：{_driver_message(e)}")
            continue
        if not row.prefix and found and found[0][3].strip() not in KINDS:
            errors.append(f"{src.display()}：対応していない種類です（{found[0][3].strip()}）")
            continue
        found = [r for r in found if r[3].strip() in KINDS]
        if not found:
            errors.append(f"{src.display()}：移行元に見つかりません")
            continue
        for r in found:
            key = (r[0], r[4])
            if key in seen:
                continue
            try:
                t = _build(conn, r)
            except pyodbc.Error as e:  # そのオブジェクトだけ誤りにして続ける
                errors.append(f"{ObjName(r[0], r[1], r[2]).display()}：移行元のカタログを読めません："
                              f"{_driver_message(e)}")
                continue
            seen.add(key)
            if not row.prefix and row.dst.strip():
                t.dst = parse_name(row.dst)
            targets.append(t)
    return targets, errors


def load_dependencies(conn: pyodbc.Connection, object_ids: list[int]) -> dict[Key, set[Key]]:
    """渡したオブジェクトどうし（同じ DB）の依存。{依存する側: {依存される側}}。"""
    cur = conn.cursor()
    db = cur.execute("SELECT DB_NAME()").fetchone()[0]
    wanted = set(object_ids)
    deps: dict[Key, set[Key]] = {}
    ids = sorted(wanted)
    for i in range(0, len(ids), 1000):
        chunk = ids[i:i + 1000]
        marks = ",".join("?" * len(chunk))
        cur.execute(
            "SELECT DISTINCT referencing_id, referenced_id FROM sys.sql_expression_dependencies "
            f"WHERE referenced_id IS NOT NULL AND referenced_database_name IS NULL "
            f"AND referencing_id IN ({marks})", *chunk)
        for a, b in cur.fetchall():
            if a != b and b in wanted:
                deps.setdefault((db, a), set()).add((db, b))
    return deps


def order_by_dependencies(targets: list[Target], deps: dict[Key, set[Key]]) -> tuple[list[Target], bool]:
    """依存されるものを先に。同じ深さは 表→関数→ビュー→プロシージャ→トリガー、さらに元の順。
    循環なら元の順のまま返し、2 つ目が True。"""
    keys = [(t.src.db, t.object_id) for t in targets]
    inset = set(keys)
    need = {k: {d for d in deps.get(k, set()) if d in inset and d != k} for k in keys}
    depth: dict[Key, int] = {}
    pending = set(keys)
    level = 0
    while pending:
        ready = {k for k in pending if all(d in depth for d in need[k])}
        if not ready:
            return list(targets), True
        for k in ready:
            depth[k] = level
        pending -= ready
        level += 1
    idx = {k: i for i, k in enumerate(keys)}
    order = sorted(keys, key=lambda k: (depth[k], _RANK[targets[idx[k]].kind], idx[k]))
    return [targets[idx[k]] for k in order], False
