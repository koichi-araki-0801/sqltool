"""表のデータを bcp とグローバル一時表で入れ替える。1 表の入替を 1 トランザクションで行う。"""
import os
import re
import shutil
import tempfile
import threading
from datetime import datetime
from pathlib import Path

import pyodbc

from sqltool import bcp, db
from sqltool.apply import Outcome
from sqltool.catalog import Target
from sqltool.config import Server
from sqltool.names import ObjName, quote


def temp_name(obj: ObjName) -> str:
    safe = re.sub(r"[^0-9A-Za-z]", "_", obj.name)
    return f"##swap_{safe}_{os.getpid()}_{datetime.now().strftime('%H%M%S%f')[:9]}"


def expected_count(delete: bool, before: int, src: int) -> int:
    return src if delete else before + src


def columns_differ(src_cols: list[str], dst_cols: list[str]) -> bool:
    return list(src_cols) != list(dst_cols)


class _Cancel(Exception):
    pass


def _check(cancel: threading.Event) -> None:
    if cancel.is_set():
        raise _Cancel()


def _dst_columns(cur, t: Target) -> list[tuple[str, bool, bool, bool]]:
    """(名前, 入れる列か, IDENTITY か) を column_id 順に。入れない列は計算列と rowversion。"""
    cur.execute(
        "SELECT name, is_computed, CASE WHEN system_type_id = 189 THEN 1 ELSE 0 END, is_identity "
        "FROM sys.columns WHERE object_id = OBJECT_ID(?) ORDER BY column_id", t.dst.three_part())
    return [(r[0], bool(r[1]), bool(r[2]), bool(r[3])) for r in cur.fetchall()]


def _count(cur, table: str) -> int:
    return int(cur.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def _drop_temp(conn, name: str) -> None:
    try:
        conn.rollback()
        conn.cursor().execute(f"IF OBJECT_ID('tempdb..{name}') IS NOT NULL DROP TABLE {name}")
        conn.commit()
    except pyodbc.Error:
        pass


def swap_table(src: Server, dst: Server, t: Target, folder: Path, delete: bool,
               dry_run: bool, cancel: threading.Event) -> Outcome:
    d = t.dst.display()
    msgs: list[tuple[str, str]] = []

    def err(text: str) -> Outcome:
        msgs.append(("ERROR", text))
        return Outcome("error", msgs)

    tmpdir = Path(tempfile.mkdtemp(prefix="sqltool_swap_"))
    temp = temp_name(t.dst)
    conn = None
    try:
        conn = db.connect(dst, t.dst.db)
        cur = conn.cursor()
        cols = _dst_columns(cur, t)
        if columns_differ(t.columns, [c[0] for c in cols]):
            return err(f"{d}：移行元と列が違うため入替しません")
        insert_cols = [c[0] for c in cols if not c[1] and not c[2]]
        has_identity = any(c[3] for c in cols)
        _check(cancel)

        backup = Path(folder) / "backup" / f"{t.dst.file_stem()}.bcp"
        backup.parent.mkdir(parents=True, exist_ok=True)
        bcp.run(bcp.out_cmd(dst, t.dst, backup), cancel)
        _check(cancel)

        data = tmpdir / "src.bcp"
        bcp.run(bcp.out_cmd(src, t.src, data), cancel)
        _check(cancel)

        cur.execute(f"SELECT TOP 0 * INTO {temp} FROM {t.dst.three_part()}")
        conn.commit()  # 一時表の作成を先に確定し、別接続の bcp が待たされないようにする
        bcp.run(bcp.in_cmd(dst, temp, data), cancel)
        _check(cancel)

        before = _count(cur, t.dst.three_part())
        n_src = _count(cur, temp)
        tbl = t.dst.three_part()
        collist = ", ".join(quote(c) for c in insert_cols)
        if delete:
            cur.execute(f"DELETE FROM {tbl}")
        _check(cancel)
        if has_identity:
            cur.execute(f"SET IDENTITY_INSERT {tbl} ON")
        cur.execute(f"INSERT INTO {tbl} ({collist}) SELECT {collist} FROM {temp}")
        if has_identity:
            cur.execute(f"SET IDENTITY_INSERT {tbl} OFF")
        after = _count(cur, tbl)
        want = expected_count(delete, before, n_src)
        if after != want:
            conn.rollback()
            return err(f"{d}：件数が合いません（期待 {want} 行・実際 {after} 行）")
        msgs.append(("INFO", f"{d}：件数の照合 OK（移行元 {n_src} 行・移行先 {before} 行 → {after} 行）"))
        _check(cancel)
        if dry_run:
            conn.rollback()
            msgs.append(("DRY", f"{d}：入替できます（dry-run のため ROLLBACK しました）"))
        else:
            conn.commit()
            msgs.append(("INFO", f"{d}：入替しました"))
        return Outcome("ok", msgs)
    except (_Cancel, bcp.Cancelled):
        _rollback(conn)
        return err(f"{d}：中止しました（ROLLBACK 済み）")
    except FileNotFoundError:
        _rollback(conn)
        return err(f"{d}：bcp が見つかりません（SQL Server のコマンドラインツールを入れてください）")
    except Exception as e:  # noqa: BLE001 - どんな失敗でもその表だけ戻して次へ
        _rollback(conn)
        return err(f"{d}：入替に失敗しました（ROLLBACK しました）：{e}")
    finally:
        if conn is not None:
            _drop_temp(conn, temp)
            try:
                conn.close()
            except pyodbc.Error:
                pass
        shutil.rmtree(tmpdir, ignore_errors=True)


def _rollback(conn) -> None:
    if conn is not None:
        try:
            conn.rollback()
        except pyodbc.Error:
            pass
