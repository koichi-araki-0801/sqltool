import dataclasses

import pytest

from sqltool import apply, catalog
from sqltool.model import TargetRow

pytestmark = pytest.mark.db


def _target(src_conn, name):
    ts, errs = catalog.resolve(lambda db: src_conn("SqltoolA"), [TargetRow(f"SqltoolA.dbo.{name}", "", False)])
    assert not errs
    return ts[0]


def _oid(dst, name):
    return dst.cursor().execute("SELECT OBJECT_ID(?)", f"dbo.{name}").fetchone()[0]


def _run(src_conn, dst_conn, name, tmp_path, dry_run=False):
    t = _target(src_conn, name)
    return apply.apply_object(src_conn("SqltoolA"), dst_conn("SqltoolA"), t, tmp_path, dry_run), t


def _kinds(out):
    return [k for k, _ in out.messages]


def test_apply_creates_new_view(src_conn, dst_conn, tmp_path):
    out, _ = _run(src_conn, dst_conn, "v_Fee", tmp_path)
    assert out.status == "ok"
    assert ("INFO", "SqltoolA.dbo.v_Fee：反映しました") in out.messages
    fresh = dst_conn("SqltoolA")
    assert _oid(fresh, "v_Fee") is not None
    granted = fresh.cursor().execute(
        "SELECT COUNT(*) FROM sys.database_permissions p JOIN sys.database_principals g "
        "ON g.principal_id = p.grantee_principal_id WHERE p.major_id = OBJECT_ID('dbo.v_Fee') AND g.name = 'role_read'"
    ).fetchone()[0]
    assert granted == 1


def test_apply_dry_run_leaves_nothing(src_conn, dst_conn, tmp_path):
    out, _ = _run(src_conn, dst_conn, "v_Fee", tmp_path, dry_run=True)
    assert out.status == "ok"
    assert ("DRY", "SqltoolA.dbo.v_Fee：反映できます（dry-run のため ROLLBACK しました）") in out.messages
    assert _oid(dst_conn("SqltoolA"), "v_Fee") is None
    assert not (tmp_path / "backup").exists()


def test_apply_backs_up_existing(src_conn, dst_conn, tmp_path):
    d = dst_conn("SqltoolA")
    d.cursor().execute("CREATE PROCEDURE dbo.usp_Fee AS SELECT 1 AS OldVersion;")
    d.commit()
    out, _ = _run(src_conn, dst_conn, "usp_Fee", tmp_path)
    assert out.status == "ok"
    backup = (tmp_path / "backup" / "SqltoolA.dbo.usp_Fee.sql").read_text(encoding="utf-8-sig")
    assert "OldVersion" in backup
    now = dst_conn("SqltoolA").cursor().execute("SELECT OBJECT_DEFINITION(OBJECT_ID('dbo.usp_Fee'))").fetchone()[0]
    assert "OldVersion" not in now


def test_apply_dry_run_still_backs_up(src_conn, dst_conn, tmp_path):
    d = dst_conn("SqltoolA")
    d.cursor().execute("CREATE PROCEDURE dbo.usp_Fee AS SELECT 1 AS OldVersion;")
    d.commit()
    out, _ = _run(src_conn, dst_conn, "usp_Fee", tmp_path, dry_run=True)
    assert out.status == "ok"
    assert (tmp_path / "backup" / "SqltoolA.dbo.usp_Fee.sql").exists()
    now = dst_conn("SqltoolA").cursor().execute("SELECT OBJECT_DEFINITION(OBJECT_ID('dbo.usp_Fee'))").fetchone()[0]
    assert "OldVersion" in now


def test_apply_skips_same(src_conn, dst_conn, tmp_path):
    out, _ = _run(src_conn, dst_conn, "v_Fee", tmp_path)
    assert out.status == "ok"
    out, _ = _run(src_conn, dst_conn, "v_Fee", tmp_path)
    assert out.status == "skip"
    backup = tmp_path / "backup" / "SqltoolA.dbo.v_Fee.sql"
    assert out.messages == [("INFO", f"SqltoolA.dbo.v_Fee：退避しました（{backup}）"),
                            ("INFO", "SqltoolA.dbo.v_Fee：移行元と同じ定義のため飛ばしました")]


def test_apply_skips_same_table(src_conn, dst_conn, tmp_path):
    out, _ = _run(src_conn, dst_conn, "Fee", tmp_path)
    assert out.status == "skip"


def test_apply_grants_only_when_definition_same(src_conn, dst_conn, tmp_path):
    _run(src_conn, dst_conn, "v_Fee", tmp_path)
    d = dst_conn("SqltoolA")
    d.cursor().execute("REVOKE SELECT ON dbo.v_Fee FROM role_read")
    d.commit()
    out, t = _run(src_conn, dst_conn, "v_Fee", tmp_path)
    assert out.status == "ok"
    assert ("INFO", "SqltoolA.dbo.v_Fee：権限だけ反映しました") in out.messages
    perms = apply.current_script(dst_conn("SqltoolA"), t)
    assert "GRANT SELECT ON [dbo].[v_Fee] TO [role_read]" in perms
    assert _run(src_conn, dst_conn, "v_Fee", tmp_path)[0].status == "skip"


def test_apply_skips_grant_to_missing_principal(src_conn, dst_conn, tmp_path):
    out, _ = _run(src_conn, dst_conn, "usp_Fee", tmp_path)
    assert out.status == "ok"
    warns = [m for k, m in out.messages if k == "WARN"]
    assert warns == ["SqltoolA.dbo.usp_Fee：移行先に role_only_src が無いため、権限の文を飛ばしました"
                     "（GRANT EXECUTE ON [dbo].[usp_Fee] TO [role_only_src];）"]
    assert _oid(dst_conn("SqltoolA"), "usp_Fee") is not None
    # 2 回目：権限は永久に同じにならないが、定義が同じなら飛ばし、WARN は毎回出す
    out, _ = _run(src_conn, dst_conn, "usp_Fee", tmp_path)
    assert out.status == "skip"
    assert [k for k, _ in out.messages] == ["WARN", "INFO", "INFO"]


def test_apply_error_15151_fallback_warns(src_conn, dst_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(apply, "missing_principals", lambda conn, perms: [])
    out, _ = _run(src_conn, dst_conn, "usp_Fee", tmp_path)
    assert out.status == "ok"
    assert [k for k, _ in out.messages].count("WARN") == 1
    assert _oid(dst_conn("SqltoolA"), "usp_Fee") is not None


def test_apply_table_definition_differs_is_error(src_conn, dst_conn, tmp_path):
    out, _ = _run(src_conn, dst_conn, "Price", tmp_path)
    assert out.status == "error"
    assert ("ERROR", "SqltoolA.dbo.Price：表の定義が違うため反映しません（作り直しはしません）") in out.messages
    assert (tmp_path / "backup" / "SqltoolA.dbo.Price.sql").exists()


def test_apply_new_table(src_conn, dst_conn, tmp_path):
    out, _ = _run(src_conn, dst_conn, "FeeX", tmp_path)
    assert out.status == "ok"
    assert _oid(dst_conn("SqltoolA"), "FeeX") is not None


def test_apply_failure_rolls_back(src_conn, dst_conn, tmp_path):
    # 移行先名を存在しないスキーマにして CREATE を失敗させる
    t = _target(src_conn, "v_Fee")
    t = dataclasses.replace(t, dst=dataclasses.replace(t.dst, schema="nosuch"))
    out = apply.apply_object(src_conn("SqltoolA"), dst_conn("SqltoolA"), t, tmp_path, False)
    assert out.status == "error"
    kind, text = out.messages[-1]
    assert kind == "ERROR"
    assert text.startswith("SqltoolA.nosuch.v_Fee：反映に失敗しました（ROLLBACK しました）：")


def test_apply_renamed_destination(src_conn, dst_conn, tmp_path):
    t = _target(src_conn, "v_Fee")
    t = dataclasses.replace(t, dst=dataclasses.replace(t.dst, name="v_Fee2"))
    out = apply.apply_object(src_conn("SqltoolA"), dst_conn("SqltoolA"), t, tmp_path, False)
    assert out.status == "ok"
    assert _oid(dst_conn("SqltoolA"), "v_Fee2") is not None


def test_missing_principals(src_conn, dst_conn):
    from sqltool import catalog
    t = _target(src_conn, "usp_Fee")
    perms = catalog.permissions(src_conn("SqltoolA"), t)
    assert apply.missing_principals(dst_conn("SqltoolA"), perms) == ["role_only_src"]


def test_current_script_none_when_absent(src_conn, dst_conn):
    assert apply.current_script(dst_conn("SqltoolA"), _target(src_conn, "v_Fee")) is None


def test_apply_foreign_object_type_is_error(src_conn, dst_conn, tmp_path):
    d = dst_conn("SqltoolA")
    d.cursor().execute("CREATE SYNONYM dbo.v_Fee FOR dbo.Fee")
    d.commit()
    out, _ = _run(src_conn, dst_conn, "v_Fee", tmp_path)
    assert out.status == "error"
    assert ("ERROR", "SqltoolA.dbo.v_Fee：移行先に別の種類のオブジェクトがあるため反映しません（SN）") in out.messages
    assert not (tmp_path / "backup").exists()


def test_apply_kind_mismatch_is_error(src_conn, dst_conn, tmp_path):
    d = dst_conn("SqltoolA")
    d.cursor().execute("CREATE VIEW dbo.usp_Fee AS SELECT 1 AS x")
    d.commit()
    out, _ = _run(src_conn, dst_conn, "usp_Fee", tmp_path)
    assert out.status == "error"
    assert ("ERROR", "SqltoolA.dbo.usp_Fee：移行先に別の種類のオブジェクトがあるため反映しません（V）") in out.messages
    now = dst_conn("SqltoolA").cursor().execute("SELECT OBJECT_DEFINITION(OBJECT_ID('dbo.usp_Fee'))").fetchone()[0]
    assert "SELECT 1 AS x" in now


def test_apply_extra_dst_grant_is_kept_and_reported(src_conn, dst_conn, tmp_path):
    _run(src_conn, dst_conn, "v_Fee", tmp_path)
    d = dst_conn("SqltoolA")
    d.cursor().execute("GRANT SELECT ON dbo.v_Fee TO guest")
    d.commit()
    out, _ = _run(src_conn, dst_conn, "v_Fee", tmp_path)
    assert out.status == "skip"
    assert ("INFO", "SqltoolA.dbo.v_Fee：移行先にだけある権限があります（取り消しはしません）："
                    "GRANT SELECT ON [dbo].[v_Fee] TO [guest];") in out.messages


def test_apply_different_state_counts_as_different(src_conn, dst_conn, tmp_path):
    _run(src_conn, dst_conn, "v_Fee", tmp_path)
    d = dst_conn("SqltoolA")
    d.cursor().execute("DENY SELECT ON dbo.v_Fee TO role_read")
    d.commit()
    out, _ = _run(src_conn, dst_conn, "v_Fee", tmp_path)
    assert out.status == "ok"
    assert ("INFO", "SqltoolA.dbo.v_Fee：権限だけ反映しました") in out.messages
    # 置き換える DENY は「移行先にだけある権限」に出さない
    assert not any("移行先にだけある権限" in m for _, m in out.messages)


def test_apply_later_grant_failure_rolls_back_definition(src_conn, dst_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(apply.catalog, "grant_sql", lambda p, two: "GRANT BOGUS ON NOWHERE TO NOONE;")
    out, _ = _run(src_conn, dst_conn, "v_Fee", tmp_path)
    assert out.status == "error"
    assert out.messages[-1][1].startswith("SqltoolA.dbo.v_Fee：反映に失敗しました（ROLLBACK しました）：")
    assert _oid(dst_conn("SqltoolA"), "v_Fee") is None


def _add_crlf_view(src_conn):
    s = src_conn("SqltoolA")
    s.cursor().execute("CREATE VIEW dbo.v_Crlf AS\r\nSELECT FeeId FROM dbo.Fee\r\n")
    s.commit()


def test_compare_object_matches_apply(src_conn, dst_conn, tmp_path):
    _add_crlf_view(src_conn)
    t = _target(src_conn, "v_Crlf")
    assert apply.compare_object(src_conn("SqltoolA"), dst_conn("SqltoolA"), t) == "新規"
    assert _run(src_conn, dst_conn, "v_Crlf", tmp_path)[0].status == "ok"
    assert apply.compare_object(src_conn("SqltoolA"), dst_conn("SqltoolA"), t) == "同じ"
    assert _run(src_conn, dst_conn, "v_Crlf", tmp_path)[0].status == "skip"


def test_compare_object_rules(src_conn, dst_conn, tmp_path):
    _run(src_conn, dst_conn, "v_Fee", tmp_path)
    d = dst_conn("SqltoolA")
    d.cursor().execute("GRANT SELECT ON dbo.v_Fee TO guest")  # 移行先にだけある権限は「同じ」のまま
    d.commit()
    v = _target(src_conn, "v_Fee")
    assert apply.compare_object(src_conn("SqltoolA"), dst_conn("SqltoolA"), v) == "同じ"
    d.cursor().execute("REVOKE SELECT ON dbo.v_Fee FROM role_read")
    d.commit()
    assert apply.compare_object(src_conn("SqltoolA"), dst_conn("SqltoolA"), v) == "違う"
    # 移行先に無い相手への GRANT は数えない
    _run(src_conn, dst_conn, "usp_Fee", tmp_path)
    usp = _target(src_conn, "usp_Fee")
    assert apply.compare_object(src_conn("SqltoolA"), dst_conn("SqltoolA"), usp) == "同じ"
    price = _target(src_conn, "Price")
    got = apply.compare(src_conn("SqltoolA"), dst_conn("SqltoolA"), price)
    assert (got.diff, got.definition_differs) == ("違う", True)


def test_apply_logs_backup_path(src_conn, dst_conn, tmp_path):
    d = dst_conn("SqltoolA")
    d.cursor().execute("CREATE PROCEDURE dbo.usp_Fee AS SELECT 1 AS OldVersion;")
    d.commit()
    out, _ = _run(src_conn, dst_conn, "usp_Fee", tmp_path)
    path = tmp_path / "backup" / "SqltoolA.dbo.usp_Fee.sql"
    assert ("INFO", f"SqltoolA.dbo.usp_Fee：退避しました（{path}）") in out.messages


def test_apply_warns_about_indexes_it_cannot_carry(src_conn, dst_conn, tmp_path):
    s = src_conn("SqltoolA")
    s.cursor().execute("CREATE TABLE dbo.Cs (Id int NOT NULL, V int NULL)")
    s.cursor().execute("CREATE CLUSTERED COLUMNSTORE INDEX CCI_Cs ON dbo.Cs")
    s.commit()
    warn = ("WARN", "SqltoolA.dbo.Cs：未対応の索引は作りません（CCI_Cs）")
    out, t = _run(src_conn, dst_conn, "Cs", tmp_path)
    assert out.status == "ok", out.messages
    assert warn in out.messages
    # 索引の違いを「定義が違う」と数えると、2 回目から反映も入替も止まる
    out, _ = _run(src_conn, dst_conn, "Cs", tmp_path)
    assert out.status == "skip", out.messages
    assert warn in out.messages
    assert apply.compare_object(s, dst_conn("SqltoolA"), t) == "同じ"
    assert "-- 未対応の索引: CCI_Cs" in catalog.script_for(s, t)  # 抽出したファイルには残す
