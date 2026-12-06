import dataclasses
import re

import pytest

from sqltool import catalog, scripter
from sqltool.names import ObjName
from sqltool.rows import TargetRow
from sqltool.scripter import Permission


def _target(src_conn, name, dst=None):
    ts, errs = catalog.resolve(lambda db: src_conn, [TargetRow(f"SqltoolA.dbo.{name}", "", False)])
    assert not errs
    t = ts[0]
    return dataclasses.replace(t, dst=dst) if dst else t


def _batches(script):
    out, cur = [], []
    for line in script.split("\n"):
        if line.strip() == "GO":
            out.append("\n".join(cur))
            cur = []
        else:
            cur.append(line)
    out.append("\n".join(cur))
    return [b for b in out if b.strip()]


def test_grant_sql_variants():
    assert scripter.grant_sql(Permission("GRANT", "SELECT", "role_read", ()), "[dbo].[v]") == \
        "GRANT SELECT ON [dbo].[v] TO [role_read];"
    assert scripter.grant_sql(Permission("GRANT", "SELECT", "r", ("c1", "c2")), "[dbo].[t]") == \
        "GRANT SELECT ON [dbo].[t] ([c1], [c2]) TO [r];"
    assert scripter.grant_sql(Permission("GRANT_WITH_GRANT_OPTION", "EXECUTE", "r", ()), "[dbo].[p]") == \
        "GRANT EXECUTE ON [dbo].[p] TO [r] WITH GRANT OPTION;"
    assert scripter.grant_sql(Permission("DENY", "DELETE", "r]x", ()), "[dbo].[t]") == \
        "DENY DELETE ON [dbo].[t] TO [r]]x];"


@pytest.mark.db
def test_module_create_or_alter(src_conn):
    c = src_conn("SqltoolA")
    for name, head in (("usp_Fee", "CREATE OR ALTER PROCEDURE [dbo].[usp_Fee]"),
                       ("v_Fee", "CREATE OR ALTER VIEW [dbo].[v_Fee]"),
                       ("fn_Rate", "CREATE OR ALTER FUNCTION [dbo].[fn_Rate]"),
                       ("tr_Log_T", "CREATE OR ALTER TRIGGER [dbo].[tr_Log_T]")):
        text = scripter.module_definition(c, _target(c, name))
        assert text.startswith(head), text[:80]
    assert "ON dbo.Log_T" in scripter.module_definition(c, _target(c, "tr_Log_T"))


@pytest.mark.db
def test_module_renamed_to_dst(src_conn):
    c = src_conn("SqltoolA")
    t = _target(c, "usp_Fee", ObjName("SqltoolA", "dbo", "usp_Fee_new"))
    assert scripter.module_definition(c, t).startswith("CREATE OR ALTER PROCEDURE [dbo].[usp_Fee_new]")


@pytest.mark.parametrize("text,expected", [
    ("-- c\n/* x */ create  proc [s].[n] as select 1", "-- c\n/* x */ CREATE OR ALTER proc [D].[X] as select 1"),
    ("CREATE PROC n AS select 1", "CREATE OR ALTER PROC [D].[X] AS select 1"),
    ("CREATE OR ALTER VIEW /*c*/ s . [n] AS select 1", "CREATE OR ALTER VIEW /*c*/ [D].[X] AS select 1"),
    ("CREATE FUNCTION dbo.f(@x int) RETURNS int AS BEGIN RETURN 1 END",
     "CREATE OR ALTER FUNCTION [D].[X](@x int) RETURNS int AS BEGIN RETURN 1 END"),
    ("CREATE TRIGGER [a].[tr] ON dbo.T AFTER INSERT AS SELECT 1",
     "CREATE OR ALTER TRIGGER [D].[X] ON dbo.T AFTER INSERT AS SELECT 1"),
    ("CREATE PROCEDURE [名 前]]x] AS select 1", "CREATE OR ALTER PROCEDURE [D].[X] AS select 1"),
])
def test_rewrite_definition(text, expected):
    assert scripter.rewrite_definition(text, ObjName("DB", "D", "X"), "src") == expected


def test_rewrite_definition_unparsable():
    with pytest.raises(scripter.ScriptError, match="定義を取得できません"):
        scripter.rewrite_definition(None, ObjName("DB", "D", "X"), "DB.dbo.x")
    with pytest.raises(scripter.ScriptError):
        scripter.rewrite_definition("-- nothing here", ObjName("DB", "D", "X"), "DB.dbo.x")


@pytest.mark.db
def test_table_ddl_runs_on_empty_db(src_conn, dst_conn):
    sc = src_conn("SqltoolA")
    t = _target(sc, "Fee", ObjName("SqltoolEmpty", "dbo", "Fee"))
    ddl = scripter.table_ddl(sc, t)
    assert "FOREIGN KEY" not in ddl
    dc = dst_conn("SqltoolEmpty")
    for b in _batches(scripter.script_for(sc, t)):
        dc.cursor().execute(b)
    dc.commit()

    def shape(conn):
        cur = conn.cursor()
        cols = cur.execute(
            "SELECT c.name, ty.name, c.max_length, c.precision, c.scale, c.is_nullable, c.is_identity "
            "FROM sys.columns c JOIN sys.types ty ON ty.user_type_id = c.user_type_id "
            "WHERE c.object_id = OBJECT_ID(N'dbo.Fee') ORDER BY c.column_id").fetchall()
        idx = cur.execute(
            "SELECT name, type, is_primary_key, is_unique FROM sys.indexes "
            "WHERE object_id = OBJECT_ID(N'dbo.Fee') AND type > 0 ORDER BY name").fetchall()
        dflt = cur.execute("SELECT name, definition FROM sys.default_constraints "
                           "WHERE parent_object_id = OBJECT_ID(N'dbo.Fee')").fetchall()
        return ([tuple(r) for r in cols], [tuple(r) for r in idx], [tuple(r) for r in dflt])

    s, d = shape(sc), shape(dc)
    assert s == d
    assert len(d[0]) == 3 and sum(1 for r in d[0] if r[6]) == 1
    assert len(d[1]) == 2 and d[2][0][0] == "DF_Fee_Amount"


@pytest.mark.db
def test_table_ddl_types(src_conn, dst_conn):
    sc = src_conn("SqltoolA")
    sc.cursor().execute(
        "CREATE TABLE dbo.Ty (a int IDENTITY(5,2) NOT NULL, b nvarchar(max) NULL, c varchar(30) NOT NULL, "
        "d decimal(10,3) NULL, e datetime2(3) NULL, f varbinary(max) NULL, g nchar(4) NULL, h float NULL, "
        "i AS (a * 2) PERSISTED, j AS (a + 1), k varchar(10) COLLATE Japanese_CI_AS NULL, "
        "CONSTRAINT UQ_Ty UNIQUE NONCLUSTERED (c DESC, d), CONSTRAINT PK_Ty PRIMARY KEY CLUSTERED (a));"
        "CREATE NONCLUSTERED INDEX IX_Ty ON dbo.Ty (d) INCLUDE (g) WHERE d IS NOT NULL;")
    sc.commit()
    t = _target(sc, "Ty", ObjName("SqltoolEmpty", "dbo", "Ty"))
    dc = dst_conn("SqltoolEmpty")
    for b in _batches(scripter.script_for(sc, t)):
        dc.cursor().execute(b)
    dc.commit()
    q = ("SELECT c.name, ty.name, c.max_length, c.precision, c.scale, c.is_nullable, c.collation_name, "
         "ISNULL(cc.definition, ''), ISNULL(cc.is_persisted, 0), ISNULL(CONVERT(varchar(20), ic.seed_value), ''), "
         "ISNULL(CONVERT(varchar(20), ic.increment_value), '') "
         "FROM sys.columns c JOIN sys.types ty ON ty.user_type_id = c.user_type_id "
         "LEFT JOIN sys.computed_columns cc ON cc.object_id = c.object_id AND cc.column_id = c.column_id "
         "LEFT JOIN sys.identity_columns ic ON ic.object_id = c.object_id AND ic.column_id = c.column_id "
         "WHERE c.object_id = OBJECT_ID(N'dbo.Ty') ORDER BY c.column_id")
    iq = ("SELECT i.name, i.type, i.is_unique, i.is_unique_constraint, i.is_primary_key, ISNULL(i.filter_definition, ''), "
          "(SELECT STRING_AGG(CONCAT(c.name, ':', ic.is_descending_key, ':', ic.is_included_column), ',') "
          "WITHIN GROUP (ORDER BY ic.index_column_id) FROM sys.index_columns ic "
          "JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id "
          "WHERE ic.object_id = i.object_id AND ic.index_id = i.index_id) "
          "FROM sys.indexes i WHERE i.object_id = OBJECT_ID(N'dbo.Ty') AND i.type > 0 ORDER BY i.name")
    for sql in (q, iq):
        assert [tuple(r) for r in sc.cursor().execute(sql).fetchall()] == \
            [tuple(r) for r in dc.cursor().execute(sql).fetchall()]


@pytest.mark.db
def test_permissions_listed(src_conn):
    c = src_conn("SqltoolA")
    perms = scripter.permissions(c, _target(c, "v_Fee"))
    assert perms == [Permission("GRANT", "SELECT", "role_read", ())]
    perms = scripter.permissions(c, _target(c, "usp_Fee"))
    assert perms == [Permission("GRANT", "EXECUTE", "role_only_src", ())]


@pytest.mark.db
def test_permissions_column_and_deny(src_conn):
    c = src_conn("SqltoolA")
    c.cursor().execute("GRANT SELECT ON dbo.Fee (FeeId, Amount) TO role_read WITH GRANT OPTION;"
                       "DENY DELETE ON dbo.Fee TO role_read;")
    c.commit()
    perms = scripter.permissions(c, _target(c, "Fee"))
    assert perms == [Permission("DENY", "DELETE", "role_read", ()),
                     Permission("GRANT_WITH_GRANT_OPTION", "SELECT", "role_read", ("FeeId", "Amount"))]


@pytest.mark.db
def test_script_for_module_with_grants(src_conn):
    c = src_conn("SqltoolA")
    t = _target(c, "v_Fee", ObjName("SqltoolB", "dbo", "v_Fee2"))
    text = scripter.script_for(c, t)
    assert text.startswith("USE [SqltoolB];\nGO\nSET ANSI_NULLS ON;\nGO\nSET QUOTED_IDENTIFIER ON;\nGO\nCREATE OR ALTER VIEW [dbo].[v_Fee2]")
    assert "\r\n" not in text.split("\nGO\n")[0]
    assert text.endswith("\nGO\nGRANT SELECT ON [dbo].[v_Fee2] TO [role_read];\nGO\n")
    assert scripter.script_for(c, _target(c, "Price")).endswith(");\nGO\n")


@pytest.mark.db
def test_extract_japanese_name(src_conn, tmp_path):
    c = src_conn("SqltoolA")
    t = _target(c, "顧客")
    path = scripter.write_extract(tmp_path, t, scripter.script_for(c, t))
    assert path == tmp_path / "extract" / "SqltoolA.dbo.顧客.sql"
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    assert "顧客ID" in text and "顧客" in text
    assert not re.search(r"\r\r", text)


@pytest.mark.db
def test_table_ddl_keeps_clr_columns(src_conn, dst_conn):
    sc = src_conn("SqltoolA")
    sc.cursor().execute("CREATE TABLE dbo.Clr (id int NOT NULL, h hierarchyid NULL, g geography NULL);")
    sc.commit()
    t = _target(sc, "Clr", ObjName("SqltoolEmpty", "dbo", "Clr"))
    dc = dst_conn("SqltoolEmpty")
    for b in _batches(scripter.script_for(sc, t)):
        dc.cursor().execute(b)
    dc.commit()
    q = ("SELECT c.name, ty.name FROM sys.columns c JOIN sys.types ty ON ty.user_type_id = c.user_type_id "
         "WHERE c.object_id = OBJECT_ID(N'dbo.Clr') ORDER BY c.column_id")
    got = [tuple(r) for r in dc.cursor().execute(q).fetchall()]
    assert got == [tuple(r) for r in sc.cursor().execute(q).fetchall()]
    assert [n for n, _ in got] == ["id", "h", "g"]


@pytest.mark.db
def test_module_keeps_set_options(src_conn, dst_conn):
    sc = src_conn("SqltoolA")
    sc.cursor().execute(
        "SET QUOTED_IDENTIFIER OFF; EXEC(N'CREATE PROCEDURE dbo.usp_Q AS SELECT \"abc\" AS v;');")
    sc.commit()
    t = _target(sc, "usp_Q", ObjName("SqltoolEmpty", "dbo", "usp_Q"))
    text = scripter.script_for(sc, t)
    assert "SET QUOTED_IDENTIFIER OFF;" in text
    dc = dst_conn("SqltoolEmpty")
    for b in _batches(text):
        dc.cursor().execute(b)
    dc.commit()
    assert dc.cursor().execute("EXEC dbo.usp_Q").fetchone()[0] == "abc"
