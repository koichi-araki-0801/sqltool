"""定義と権限を移行先に反映する。1 オブジェクトの反映を 1 トランザクションで行う。"""
import re
from dataclasses import dataclass, field
from pathlib import Path

from sqltool import scripter, sqltext
from sqltool.catalog import KINDS, Target
from sqltool.scripter import Permission, ScriptError

_USE_ONLY = re.compile(r"(?is)\A\s*USE\s+(?:\[(?:[^\]]|\]\])*\]|\w+)\s*;?\s*\Z")
_RESET_SET = "SET ANSI_NULLS ON; SET QUOTED_IDENTIFIER ON;"


@dataclass
class Outcome:
    status: str  # "ok" / "skip" / "error"
    messages: list[tuple[str, str]] = field(default_factory=list)


def _dst_row(dst_conn, t: Target):
    return dst_conn.cursor().execute(
        "SELECT object_id, type FROM sys.objects WHERE object_id = OBJECT_ID(?)", t.dst.two_part()).fetchone()


def _dst_target(dst_conn, t: Target) -> Target | None:
    row = _dst_row(dst_conn, t)
    if not row or row[1].strip() not in KINDS:
        return None
    return Target(t.dst, t.dst, KINDS[row[1].strip()], row[0], None, False, False, [])


def current_script(dst_conn, t: Target) -> str | None:
    d = _dst_target(dst_conn, t)
    return None if d is None else scripter.script_for(dst_conn, d)


def missing_principals(dst_conn, perms: list[Permission]) -> list[str]:
    cur = dst_conn.cursor()
    out: list[str] = []
    for name in dict.fromkeys(p.grantee for p in perms):
        if cur.execute("SELECT 1 FROM sys.database_principals WHERE name = ?", name).fetchone() is None:
            out.append(name)
    return out


def _write_backup(folder: Path, t: Target, text: str) -> None:
    path = Path(folder) / "backup" / f"{t.dst.file_stem()}.sql"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8-sig", newline="")


def _batched(script: str) -> str:
    """バッチの前後の空行の違いを無視して比べるため、バッチに分けて GO でつなぎ直す。"""
    return "\nGO\n".join(sqltext.split_batches(script))


def _exec(cur, sql: str) -> None:
    cur.execute(sql)
    while cur.nextset():  # 複数文のバッチの後ろの文のエラーも出す
        pass


def _run_batches(cur, script: str) -> None:
    for batch in sqltext.split_batches(script):
        if not _USE_ONLY.match(batch):
            _exec(cur, batch)


def apply_object(src_conn, dst_conn, t: Target, folder: Path, dry_run: bool) -> Outcome:
    name = t.dst.display()
    msgs: list[tuple[str, str]] = []
    try:
        return _apply(src_conn, dst_conn, t, folder, dry_run, name, msgs)
    except ScriptError as e:
        dst_conn.rollback()
        return Outcome("error", msgs + [("ERROR", str(e))])
    except Exception as e:
        dst_conn.rollback()
        return Outcome("error", msgs + [("ERROR", f"{name}：反映に失敗しました（ROLLBACK しました）：{e}")])


def _apply(src_conn, dst_conn, t, folder, dry_run, name, msgs) -> Outcome:
    src_def = scripter.definition_script(src_conn, t)
    src_perms = scripter.permissions(src_conn, t)
    missing = set(missing_principals(dst_conn, src_perms))

    def skipped_warn(p: Permission) -> str:
        return (f"{name}：移行先に {p.grantee} が無いため、権限の文を飛ばしました"
                f"（{scripter.grant_sql(p, t.dst.two_part())}）")

    usable = [p for p in src_perms if p.grantee not in missing]
    warns = [("WARN", skipped_warn(p)) for p in src_perms if p.grantee in missing]

    row = _dst_row(dst_conn, t)
    dst = _dst_target(dst_conn, t)
    if row and (dst is None or dst.kind != t.kind):
        dst_conn.rollback()
        return Outcome("error", warns + [(
            "ERROR", f"{name}：移行先に別の種類のオブジェクトがあるため反映しません（{row[1].strip()}）")])

    definition_same = False
    dst_perms: list[Permission] = []
    if dst is not None:
        _write_backup(folder, t, scripter.script_for(dst_conn, dst))
        dst_def = scripter.definition_script(dst_conn, dst)
        definition_same = sqltext.compare(_batched(src_def), _batched(dst_def)) == "同じ"
        if t.kind == "表" and not definition_same:
            dst_conn.rollback()
            return Outcome("error", warns + [
                ("ERROR", f"{name}：表の定義が違うため反映しません（作り直しはしません）")])
        dst_perms = scripter.permissions(dst_conn, dst)
    to_grant = [p for p in usable if p not in dst_perms]
    extras = [p for p in dst_perms if p not in src_perms]
    extra_msgs = []
    if extras:
        stmts = " ".join(scripter.grant_sql(p, t.dst.two_part()) for p in extras)
        extra_msgs = [("INFO", f"{name}：移行先にだけある権限があります（取り消しはしません）：{stmts}")]

    if definition_same and not to_grant:
        dst_conn.rollback()
        return Outcome("skip", warns + [("INFO", f"{name}：移行元と同じ定義のため飛ばしました")] + extra_msgs)

    msgs.extend(warns)
    cur = dst_conn.cursor()
    try:
        _exec(cur, _RESET_SET)
        if not definition_same:
            _run_batches(cur, src_def)
        for p in to_grant:
            try:
                _exec(cur, scripter.grant_sql(p, t.dst.two_part()))
            except Exception as e:
                if "(15151)" not in str(e):
                    raise
                msgs.append(("WARN", skipped_warn(p)))
        _exec(cur, _RESET_SET)
        if cur.execute("SELECT XACT_STATE()").fetchone()[0] != 1:
            raise RuntimeError("トランザクションが続けられない状態になりました")
    except Exception:
        dst_conn.rollback()
        raise
    if dry_run:
        dst_conn.rollback()
        tail = "権限だけ反映できます" if definition_same else "反映できます"
        msgs.append(("DRY", f"{name}：{tail}（dry-run のため ROLLBACK しました）"))
    else:
        dst_conn.commit()
        msgs.append(("INFO", f"{name}：{'権限だけ反映しました' if definition_same else '反映しました'}"))
    return Outcome("ok", msgs + extra_msgs)
