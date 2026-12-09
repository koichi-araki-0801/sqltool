"""オブジェクトの定義・表の DDL・権限を T-SQL の文字列にする。接続は移行元の DB に向けたものを渡す。"""
import re
from dataclasses import dataclass
from pathlib import Path

from sqltool.catalog import Target
from sqltool import model
from sqltool.model import ObjName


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


def _type_sql(r) -> str:
    name, length, prec, scale = r.type_name, r.max_length, r.precision, r.scale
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
    parts = [model.quote(r.name), _type_sql(r)]
    if r.collation_name and r.collation_name != r.db_coll:
        parts.append(f"COLLATE {r.collation_name}")
    if r.is_identity:
        parts.append(f"IDENTITY({r.seed},{r.inc})")
    parts.append("NULL" if r.is_nullable else "NOT NULL")
    if r.df_name:
        parts.append(f"CONSTRAINT {model.quote(r.df_name)} DEFAULT {r.df_def}")
    return " ".join(parts)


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
        if ix.type not in (1, 2):
            after.append(f"-- 未対応の索引: {ix.name}")
            continue
        kind = "CLUSTERED" if ix.type == 1 else "NONCLUSTERED"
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
    return (f"USE {model.quote(t.dst.db)};\nGO\n" + definition_script(conn, t)
            + grants_script(permissions(conn, t), t.dst.two_part()))


def write_extract(folder: Path, t: Target, text: str) -> Path:
    path = Path(folder) / "extract" / f"{t.src.file_stem()}.sql"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8-sig", newline="")
    return path
