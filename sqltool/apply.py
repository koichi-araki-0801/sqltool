"""定義と権限を移行先に反映する。1 オブジェクトの反映を 1 トランザクションで行う。"""
import re
from dataclasses import dataclass, field
from pathlib import Path

from sqltool import catalog, model
from sqltool.catalog import KINDS, Permission, ScriptError, Target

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
    return None if d is None else catalog.script_for(dst_conn, d)


def missing_principals(dst_conn, perms: list[Permission]) -> list[str]:
    cur = dst_conn.cursor()
    out: list[str] = []
    for name in dict.fromkeys(p.grantee for p in perms):
        if cur.execute("SELECT 1 FROM sys.database_principals WHERE name = ?", name).fetchone() is None:
            out.append(name)
    return out


def _write_backup(folder: Path, t: Target, text: str) -> Path:
    path = model.unused_path(Path(folder) / "backup" / f"{t.dst.file_stem()}.sql")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8-sig", newline="")
    return path


def _batched(script: str) -> str:
    """バッチの前後の空行の違いを無視して比べるため、バッチに分けて GO でつなぎ直す。"""
    return "\nGO\n".join(model.split_batches(script))


def _exec(cur, sql: str) -> None:
    cur.execute(sql)
    while cur.nextset():  # 複数文のバッチの後ろの文のエラーも出す
        pass


def _run_batches(cur, script: str) -> None:
    for batch in model.split_batches(script):
        if not _USE_ONLY.match(batch):
            _exec(cur, batch)


@dataclass
class _State:
    """反映するかどうかを決める材料。反映（apply_object）と対象の確認（compare）で同じものを使う。"""
    t: Target
    src_def: str
    src_perms: list[Permission]
    missing: set[str]
    row: object  # 移行先の (object_id, type)。無ければ None
    dst: Target | None
    dst_def: str | None
    dst_perms: list[Permission]

    @property
    def foreign(self) -> bool:
        """移行先に同じ名前の別の種類のオブジェクトがある。"""
        return bool(self.row) and (self.dst is None or self.dst.kind != self.t.kind)

    @property
    def definition_same(self) -> bool:
        return self.dst_def is not None and model.compare_text(_batched(self.src_def), _batched(self.dst_def)) == "同じ"

    @property
    def usable(self) -> list[Permission]:
        return [p for p in self.src_perms if p.grantee not in self.missing]

    @property
    def to_grant(self) -> list[Permission]:
        """流す権限。移行先に無い相手への文は除き、移行先にすでにあるものも除く（移行先にだけある権限は見ない）。"""
        return [p for p in self.usable if p not in self.dst_perms]


def _state(src_conn, dst_conn, t: Target) -> _State:
    src_def = catalog.definition_script(src_conn, t)
    src_perms = catalog.permissions(src_conn, t)
    missing = set(missing_principals(dst_conn, src_perms))
    row = _dst_row(dst_conn, t)
    dst = _dst_target(dst_conn, t)
    st = _State(t, src_def, src_perms, missing, row, dst, None, [])
    if dst is not None and not st.foreign:
        st.dst_def = catalog.definition_script(dst_conn, dst)
        st.dst_perms = catalog.permissions(dst_conn, dst)
    return st


@dataclass(frozen=True)
class Comparison:
    diff: str  # "新規"・"同じ"・"違う"
    definition_differs: bool  # 移行先に同じ種類であり、定義が違う（表なら反映しない）


def compare(src_conn, dst_conn, t: Target) -> Comparison:
    """反映と同じ決まりで、移行先と比べる。同じなら反映は飛ばす。"""
    st = _state(src_conn, dst_conn, t)
    if st.row is None:
        return Comparison("新規", False)
    if st.foreign:
        return Comparison("違う", False)
    same = st.definition_same
    return Comparison("同じ" if same and not st.to_grant else "違う", not same)


def compare_object(src_conn, dst_conn, t: Target) -> str:
    return compare(src_conn, dst_conn, t).diff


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


def _perm_key(p: Permission) -> tuple:
    return p.grantee, p.permission, p.columns


def _apply(src_conn, dst_conn, t, folder, dry_run, name, msgs) -> Outcome:
    st = _state(src_conn, dst_conn, t)

    def skipped_warn(p: Permission) -> str:
        return (f"{name}：移行先に {p.grantee} が無いため、権限の文を飛ばしました"
                f"（{catalog.grant_sql(p, t.dst.two_part())}）")

    pre = [("WARN", skipped_warn(p)) for p in st.src_perms if p.grantee in st.missing]
    skipped = catalog.unsupported_indexes(src_conn, t)
    if skipped:
        pre.append(("WARN", f"{name}：未対応の索引は作りません（{'、'.join(skipped)}）"))
    if st.foreign:
        dst_conn.rollback()
        return Outcome("error", pre + [(
            "ERROR", f"{name}：移行先に別の種類のオブジェクトがあるため反映しません（{st.row[1].strip()}）")])

    definition_same = st.definition_same
    if st.dst is not None:
        path = _write_backup(folder, t, catalog.script_for(dst_conn, st.dst))
        pre.append(("INFO", f"{name}：退避しました（{path}）"))
        if t.kind == "表" and not definition_same:
            dst_conn.rollback()
            return Outcome("error", pre + [
                ("ERROR", f"{name}：表の定義が違うため反映しません（作り直しはしません）")])
    to_grant = st.to_grant
    replaced = {_perm_key(p) for p in to_grant}  # GRANT を DENY に替えるなど、この反映で置き換わる権限
    extras = [p for p in st.dst_perms if p not in st.src_perms and _perm_key(p) not in replaced]
    extra_msgs = []
    if extras:
        stmts = " ".join(catalog.grant_sql(p, t.dst.two_part()) for p in extras)
        extra_msgs = [("INFO", f"{name}：移行先にだけある権限があります（取り消しはしません）：{stmts}")]

    if definition_same and not to_grant:
        dst_conn.rollback()
        return Outcome("skip", pre + [("INFO", f"{name}：移行元と同じ定義のため飛ばしました")] + extra_msgs)

    msgs.extend(pre)
    cur = dst_conn.cursor()
    try:
        _exec(cur, _RESET_SET)
        if not definition_same:
            _run_batches(cur, st.src_def)
        for p in to_grant:
            try:
                _exec(cur, catalog.grant_sql(p, t.dst.two_part()))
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
