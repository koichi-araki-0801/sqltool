"""SQL Server のカタログ：接続、対象の解決（行 → オブジェクト）、定義と権限のスクリプト生成。Qt に依存しない。"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pyodbc

from sqltool import model
from sqltool.model import ObjName, Server, TargetRow


# ---- db --------------------------------------------------------------------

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


# ---- catalog ---------------------------------------------------------------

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
    has_identity: bool  # 移行元の印。入替を流すかどうかは、移行先の dst_identity・dst_trigger で決める
    columns: list[str]
    # ここから下は、入替のときに jobs.attach_dst_info が埋める
    dst_kind: Kind | None = None  # 移行先の種類（"表"・"ビュー"・None＝無い・別の種類・読めない）
    dst_base: ObjName | None = None  # 移行先がビューのとき、その裏の表（1 つに決まるときだけ）
    dst_identity: bool = False
    dst_trigger: bool = False  # 移行先がビューなら、裏の表のトリガーを確かめられないので True
    src_base: ObjName | None = None  # 移行元がビューのとき、その裏の表（1 つに決まるときだけ）


_SELECT = """
SELECT DB_NAME(), s.name, o.name, o.type, o.object_id,
  CASE WHEN o.type = 'U' THEN (SELECT SUM(p.rows) FROM sys.partitions p
                               WHERE p.object_id = o.object_id AND p.index_id IN (0, 1)) END,
  CASE WHEN EXISTS (SELECT 1 FROM sys.columns c WHERE c.object_id = o.object_id AND c.is_identity = 1)
       THEN 1 ELSE 0 END
FROM sys.objects o JOIN sys.schemas s ON s.schema_id = o.schema_id
WHERE o.is_ms_shipped = 0 AND s.name = ? AND o.name {cmp}
"""


def _columns(conn, object_id: int) -> list[str]:
    cur = conn.cursor()
    cur.execute("SELECT name FROM sys.columns WHERE object_id = ? ORDER BY column_id", object_id)
    return [r[0] for r in cur.fetchall()]


def _build(conn, r) -> Target:
    db, schema, name, typ, oid, rows, ident = r
    kind = KINDS[typ.strip()]
    n = ObjName(db, schema, name)
    return Target(n, n, kind, oid, int(rows or 0) if kind == "表" else None,
                  bool(ident), _columns(conn, oid) if kind in ("表", "ビュー") else [])


def dst_info(conn, name: ObjName) -> tuple[Kind | None, bool, bool]:
    """移行先の (種類, IDENTITY 列があるか, トリガーがあるか)。種類は "表"・"ビュー"、無いか別の種類なら None。
    ビューの IDENTITY は裏の表の印が列に引き継がれる。ビューのトリガーは、裏の表のトリガーが見えない
    （ビューにだけ権限があるアカウントでは読めない）ので、確かめられないものとして常に True にする。"""
    cur = conn.cursor()
    row = cur.execute("SELECT object_id, type FROM sys.objects WHERE object_id = OBJECT_ID(?)",
                      name.three_part()).fetchone()
    kind = {"U": "表", "V": "ビュー"}.get(row[1].strip()) if row else None
    if kind is None:
        return None, False, False
    ident = cur.execute("SELECT CASE WHEN EXISTS (SELECT 1 FROM sys.columns WHERE object_id = ? AND is_identity = 1) "
                        "THEN 1 ELSE 0 END", row[0]).fetchone()[0]
    if kind == "ビュー":
        return kind, bool(ident), True
    trig = cur.execute("SELECT CASE WHEN EXISTS (SELECT 1 FROM sys.triggers WHERE parent_id = ?) THEN 1 ELSE 0 END",
                       row[0]).fetchone()[0]
    return kind, bool(ident), bool(trig)


def view_base(conn, name: ObjName) -> ObjName | None:
    """ビューが見せている表。1 つに決まらなければ None。ビューにだけ権限があるアカウントでも読めるよう、
    sys.dm_exec_describe_first_result_set の source_* を使う（sys.sql_expression_dependencies は読めない）。"""
    rows = conn.cursor().execute(
        "SELECT DISTINCT source_database, source_schema, source_table "
        "FROM sys.dm_exec_describe_first_result_set(?, NULL, 1) WHERE is_hidden = 0 AND source_table IS NOT NULL",
        f"SELECT * FROM {name.three_part()}").fetchall()
    if len(rows) != 1:
        return None
    db, schema, table = rows[0]
    return ObjName(db or name.db, schema, table)


def cascade_children(conn, table: ObjName | None) -> list[str] | None:
    """table の行を消すと、連鎖して消える（または NULL・既定値になる）子の表。確かめられなければ None。
    外部キーは子の表の権限が無いと見えない。見えないことと無いことを区別できるのは、DB の VIEW DEFINITION が
    あるときだけなので、それが無くて 1 つも見えないときは「無い」と言わない。"""
    if table is None:
        return None
    cur = conn.cursor()
    db, oid, sees_all = cur.execute("SELECT DB_NAME(), OBJECT_ID(?), HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', "
                                    "'VIEW DEFINITION')", table.three_part()).fetchone()
    if table.db.casefold() != db.casefold() or oid is None:
        return None
    rows = cur.execute(
        "SELECT DISTINCT s.name, o.name FROM sys.foreign_keys fk "
        "JOIN sys.objects o ON o.object_id = fk.parent_object_id JOIN sys.schemas s ON s.schema_id = o.schema_id "
        "WHERE fk.referenced_object_id = ? AND fk.delete_referential_action <> 0 AND fk.is_disabled = 0 "
        "ORDER BY s.name, o.name", oid).fetchall()
    if rows:
        return [f"{schema}.{name}" for schema, name in rows]
    return [] if sees_all == 1 else None


def count_rows(conn, name: ObjName) -> int:
    return int(conn.cursor().execute(f"SELECT COUNT_BIG(*) FROM {name.three_part()}").fetchone()[0])


def _driver_message(e: Exception) -> str:
    """pyodbc の例外は (SQLSTATE, 本文)。本文だけを出す。"""
    if isinstance(e, pyodbc.Error) and len(e.args) >= 2 and isinstance(e.args[1], str):
        return e.args[1]
    return str(e)


def resolve(src_conn_for: Callable[[str], pyodbc.Connection], rows: list[TargetRow],
            warn: Callable[[str], None] = lambda msg: None) -> tuple[list[Target], list[str]]:
    """行をオブジェクトに解決し、(対象, 誤りの文) を返す。同じ移行元が 2 回出たら（前方一致で当たったものを含む）、
    移行先も同じなら後の方を使わず warn に知らせ、移行先が違えば誤りにしてどちらも使わない。"""
    conns: dict[str, pyodbc.Connection] = {}
    targets: list[Target] = []
    errors: list[str] = []
    seen: dict[Key, Target] = {}
    conflicts: set[Key] = set()
    for row in rows:
        src = model.parse_name(row.src)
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
                cur.execute(_SELECT.format(cmp="LIKE ?") + " ORDER BY o.name", src.schema, model.like_prefix(src.name))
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
            if key in conflicts:
                continue
            if key in seen:
                first = seen[key]
                dst = model.parse_name(row.dst) if not row.prefix and row.dst.strip() else first.src
                if dst.key() == first.dst.key():
                    warn(f"{first.src.display()}：同じ行が 2 つあるため、後の行を使いません")
                else:
                    conflicts.add(key)
                    errors.append(f"{first.src.display()}：移行先の違う行が 2 つあります")
                continue
            try:
                t = _build(conn, r)
            except pyodbc.Error as e:  # そのオブジェクトだけ誤りにして続ける
                errors.append(f"{ObjName(r[0], r[1], r[2]).display()}：移行元のカタログを読めません："
                              f"{_driver_message(e)}")
                continue
            seen[key] = t
            if not row.prefix and row.dst.strip():
                t.dst = model.parse_name(row.dst)
            targets.append(t)
    return [t for t in targets if (t.src.db, t.object_id) not in conflicts], errors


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


# ---- scripter --------------------------------------------------------------

class ScriptError(Exception):
    pass


@dataclass(frozen=True)
class Permission:
    state: str  # GRANT / GRANT_WITH_GRANT_OPTION / DENY
    permission: str
    grantee: str
    columns: tuple[str, ...]


_WS = r"(?:\s|--[^\n]*(?:\n|$)|/\*.*?\*/)*"
_IDENT = r'(?:\[(?:[^\]]|\]\])*\]|"(?:[^"]|"")*"|[^\s.\[\]"(),;]+)'
_HEAD = re.compile(
    rf"(?is)\A(?P<pre>{_WS})CREATE(?P<w1>{_WS})(?:OR{_WS}ALTER{_WS})?"
    rf"(?P<kind>PROCEDURE|PROC|VIEW|FUNCTION|TRIGGER)(?P<w2>{_WS})"
    rf"(?P<name>{_IDENT}(?:{_WS}\.{_WS}{_IDENT}){{0,2}})")


def rewrite_definition(text: str | None, dst: ObjName, src_display: str) -> str:
    m = _HEAD.match(text) if text else None
    if not m:
        raise ScriptError(f"{src_display}：定義を取得できません（暗号化されている可能性があります）")
    return (m["pre"] + "CREATE OR ALTER " + text[m.start("kind"):m.start("name")]
            + dst.two_part() + text[m.end("name"):])


def module_definition(conn, t: Target) -> str:
    row = conn.cursor().execute("SELECT OBJECT_DEFINITION(?)", t.object_id).fetchone()
    return rewrite_definition(row[0] if row else None, t.dst, t.src.display())


def type_text(name: str, length: int, prec: int, scale: int) -> str:
    """型の書き方。CREATE TABLE の組み立てと、入替の型の比べ方で同じものを使う。"""
    if name in ("char", "varchar", "binary", "varbinary"):
        return f"{name}({'MAX' if length == -1 else length})"
    if name in ("nchar", "nvarchar"):
        return f"{name}({'MAX' if length == -1 else length // 2})"
    if name in ("decimal", "numeric"):
        return f"{name}({prec},{scale})"
    if name in ("datetime2", "time", "datetimeoffset"):
        return f"{name}({scale})"
    return name


_COLUMNS = """
SELECT c.column_id, c.name, COALESCE(bt.name, t.name) AS type_name, c.max_length, c.precision, c.scale, c.is_nullable,
       c.collation_name, c.is_identity, CONVERT(nvarchar(40), ic.seed_value) AS seed,
       CONVERT(nvarchar(40), ic.increment_value) AS inc, cc.definition AS comp_def, cc.is_persisted,
       dc.name AS df_name, dc.definition AS df_def, CONVERT(nvarchar(256), DATABASEPROPERTYEX(DB_NAME(), 'Collation')) AS db_coll
FROM sys.columns c
JOIN sys.types t ON t.user_type_id = c.user_type_id
LEFT JOIN sys.types bt ON bt.user_type_id = t.system_type_id
LEFT JOIN sys.identity_columns ic ON ic.object_id = c.object_id AND ic.column_id = c.column_id
LEFT JOIN sys.computed_columns cc ON cc.object_id = c.object_id AND cc.column_id = c.column_id
LEFT JOIN sys.default_constraints dc ON dc.parent_object_id = c.object_id AND dc.parent_column_id = c.column_id
WHERE c.object_id = ? ORDER BY c.column_id
"""

_INDEXES = """
SELECT i.index_id, i.name, i.type, i.is_unique, i.is_primary_key, i.is_unique_constraint, i.filter_definition
FROM sys.indexes i WHERE i.object_id = ? AND i.type > 0 AND i.is_hypothetical = 0 ORDER BY i.index_id
"""

_INDEX_COLS = """
SELECT ic.index_id, c.name, ic.is_descending_key, ic.is_included_column
FROM sys.index_columns ic JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
WHERE ic.object_id = ? AND (ic.key_ordinal > 0 OR ic.is_included_column = 1)
ORDER BY ic.index_id, ic.is_included_column, ic.key_ordinal, ic.index_column_id
"""


def _column_sql(r) -> str:
    if r.comp_def is not None:
        return f"{model.quote(r.name)} AS {r.comp_def}" + (" PERSISTED" if r.is_persisted else "")
    parts = [model.quote(r.name), type_text(r.type_name, r.max_length, r.precision, r.scale)]
    if r.collation_name and r.collation_name != r.db_coll:
        parts.append(f"COLLATE {r.collation_name}")
    if r.is_identity:
        parts.append(f"IDENTITY({r.seed},{r.inc})")
    parts.append("NULL" if r.is_nullable else "NOT NULL")
    if r.df_name:
        parts.append(f"CONSTRAINT {model.quote(r.df_name)} DEFAULT {r.df_def}")
    return " ".join(parts)


_INDEX_KINDS = {1: "CLUSTERED", 2: "NONCLUSTERED"}  # 作れる索引の種類（sys.indexes.type）


def unsupported_indexes(conn, t: Target) -> list[str]:
    """表の索引のうち、CREATE TABLE のスクリプトに入れないもの（列ストアなど）の名前。"""
    if t.kind != "表":
        return []
    return [r.name for r in conn.cursor().execute(_INDEXES, t.object_id).fetchall() if r.type not in _INDEX_KINDS]


def _key_list(cols) -> str:
    return ", ".join(model.quote(n) + (" DESC" if desc else "") for n, desc in cols)


def table_ddl(conn, t: Target) -> str:
    cur = conn.cursor()
    cols = cur.execute(_COLUMNS, t.object_id).fetchall()
    keys: dict[int, list] = {}
    incl: dict[int, list] = {}
    for r in cur.execute(_INDEX_COLS, t.object_id).fetchall():
        (incl if r.is_included_column else keys).setdefault(r.index_id, []).append((r.name, r.is_descending_key))
    body = ["    " + _column_sql(r) for r in cols]
    total = cur.execute("SELECT COUNT(*) FROM sys.columns WHERE object_id = ?", t.object_id).fetchone()[0]
    if len(body) != total:
        raise ScriptError(f"{t.src.display()}：列の定義を組み立てられません")
    after: list[str] = []
    tbl = t.dst.two_part()
    for ix in cur.execute(_INDEXES, t.object_id).fetchall():
        if ix.type not in _INDEX_KINDS:
            continue  # 作らない。名前は unsupported_indexes で知らせる
        kind = _INDEX_KINDS[ix.type]
        key = _key_list(keys.get(ix.index_id, []))
        if ix.is_primary_key or ix.is_unique_constraint:
            what = "PRIMARY KEY" if ix.is_primary_key else "UNIQUE"
            body.append(f"    CONSTRAINT {model.quote(ix.name)} {what} {kind} ({key})")
            continue
        s = f"CREATE {'UNIQUE ' if ix.is_unique else ''}{kind} INDEX {model.quote(ix.name)} ON {tbl} ({key})"
        if ix.index_id in incl:
            s += f" INCLUDE ({', '.join(model.quote(n) for n, _ in incl[ix.index_id])})"
        if ix.filter_definition:
            s += f" WHERE {ix.filter_definition}"
        after.append(s + ";")
    text = f"CREATE TABLE {tbl} (\n" + ",\n".join(body) + "\n);"
    return "\n".join([text, *after])


def permissions(conn, t: Target) -> list[Permission]:
    rows = conn.cursor().execute(
        "SELECT gp.name, p.permission_name, p.state_desc, p.minor_id, c.name "
        "FROM sys.database_permissions p "
        "JOIN sys.database_principals gp ON gp.principal_id = p.grantee_principal_id "
        "LEFT JOIN sys.columns c ON c.object_id = p.major_id AND c.column_id = p.minor_id AND p.minor_id > 0 "
        "WHERE p.class = 1 AND p.major_id = ? AND p.state_desc IN ('GRANT', 'GRANT_WITH_GRANT_OPTION', 'DENY') "
        "ORDER BY p.minor_id", t.object_id).fetchall()
    grouped: dict[tuple[str, str, str, bool], list[str]] = {}
    for grantee, perm, state, minor, col in rows:
        cols = grouped.setdefault((state, perm, grantee, minor > 0), [])
        if minor:
            cols.append(col)
    out = [Permission(k[0], k[1], k[2], tuple(v)) for k, v in grouped.items()]
    return sorted(out, key=lambda p: (p.grantee, p.permission, p.state, p.columns))


def grant_sql(p: Permission, obj_two_part: str) -> str:
    verb = "DENY" if p.state == "DENY" else "GRANT"
    cols = f" ({', '.join(model.quote(c) for c in p.columns)})" if p.columns else ""
    tail = " WITH GRANT OPTION" if p.state == "GRANT_WITH_GRANT_OPTION" else ""
    return f"{verb} {p.permission} ON {obj_two_part}{cols} TO {model.quote(p.grantee)}{tail};"


def definition_script(conn, t: Target) -> str:
    """定義の部分（モジュールなら先頭の SET 文つき）。USE と権限は含めない。"""
    text = ""
    if t.kind == "表":
        defn = table_ddl(conn, t)
    else:
        defn = module_definition(conn, t)
        r = conn.cursor().execute(
            "SELECT uses_ansi_nulls, uses_quoted_identifier FROM sys.sql_modules WHERE object_id = ?",
            t.object_id).fetchone()
        if r:
            nulls, quoted = ("ON" if v else "OFF" for v in r)
            text += f"SET ANSI_NULLS {nulls};\nGO\nSET QUOTED_IDENTIFIER {quoted};\nGO\n"
    return text + f"{defn}\nGO\n"


def grants_script(perms: list[Permission], obj_two_part: str) -> str:
    if not perms:
        return ""
    return "\n".join(grant_sql(p, obj_two_part) for p in perms) + "\nGO\n"


def script_for(conn, t: Target) -> str:
    # 作らない索引の名前は、ファイルにだけ残す。比べる定義（definition_script）に入れると、移行先と必ず食い違う
    notes = "".join(f"-- 未対応の索引: {name}\n" for name in unsupported_indexes(conn, t))
    return (f"USE {model.quote(t.dst.db)};\nGO\n" + notes + definition_script(conn, t)
            + grants_script(permissions(conn, t), t.dst.two_part()))


def write_extract(folder: Path, t: Target, text: str) -> Path:
    path = model.unused_path(Path(folder) / "extract" / f"{t.src.file_stem()}.sql")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8-sig", newline="")
    return path
