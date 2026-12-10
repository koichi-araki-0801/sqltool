"""表のデータの入替：bcp コマンドの組み立てと実行、グローバル一時表を使った 1 表 1 トランザクションの入替。Qt に依存しない。"""

import os
import re
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime
from pathlib import Path

import pyodbc

from sqltool import catalog, model
from sqltool.apply import Outcome
from sqltool.catalog import Target
from sqltool.model import ObjName, Server


# ---- bcp -------------------------------------------------------------------

class BcpError(Exception):
    pass


class BcpNotFound(Exception):
    pass


class Cancelled(Exception):
    pass


def _trust(server: Server) -> list[str]:
    return ["-u"] if server.trust_server_certificate else []


def out_cmd(server: Server, obj: ObjName, file: Path) -> list[str]:
    return ["bcp", obj.three_part(), "out", str(file), "-n", "-T", "-S", server.server, *_trust(server)]


def in_cmd(server: Server, temp_table: str, file: Path) -> list[str]:
    return ["bcp", f"tempdb..{temp_table}", "in", str(file), "-n", "-E", "-T", "-S", server.server, *_trust(server)]


def run_bcp(cmd: list[str], cancel: threading.Event) -> None:
    """bcp を動かす。中止が立てば kill して Cancelled。終了コードが 0 でなければ BcpError。"""
    if cancel.is_set():
        raise Cancelled()
    try:
        # 窓の exe から動かすので、bcp のコンソールの窓を出さない
        flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **flags)
    except FileNotFoundError as e:
        raise BcpNotFound() from e
    chunks: list[bytes] = []
    reader = threading.Thread(target=lambda: chunks.append(p.stdout.read()), daemon=True)
    reader.start()
    try:
        while True:
            try:
                p.wait(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if cancel.is_set():
                    p.kill()
                    p.wait()
                    raise Cancelled() from None
    except BaseException:
        if p.poll() is None:
            p.kill()
            p.wait()
        raise
    finally:
        reader.join(timeout=5)
        p.stdout.close()
    if p.returncode != 0:
        text = b"".join(chunks).decode("oem", errors="replace")
        tail = "\n".join(text.strip().splitlines()[-20:])
        raise BcpError(tail or f"bcp が終了コード {p.returncode} で終わりました")


# ---- swap ------------------------------------------------------------------

def temp_name(obj: ObjName) -> str:
    safe = re.sub(r"[^0-9A-Za-z]", "_", obj.name)[:60]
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
    """(名前, 計算列か, rowversion か, IDENTITY か) を column_id 順に。計算列と rowversion は INSERT に入れない。"""
    cur.execute(
        "SELECT name, is_computed, CASE WHEN system_type_id = 189 THEN 1 ELSE 0 END, is_identity "
        "FROM sys.columns WHERE object_id = OBJECT_ID(?) ORDER BY column_id", t.dst.three_part())
    return [(r[0], bool(r[1]), bool(r[2]), bool(r[3])) for r in cur.fetchall()]


def _type_text(name: str, max_length: int, precision: int, scale: int) -> str:
    if name in ("decimal", "numeric"):
        return f"{name}({precision},{scale})"
    if name in ("char", "varchar", "binary", "varbinary"):
        return f"{name}({'max' if max_length == -1 else max_length})"
    if name in ("nchar", "nvarchar"):
        return f"{name}({'max' if max_length == -1 else max_length // 2})"
    if name in ("datetime2", "time", "datetimeoffset"):
        return f"{name}({scale})"
    return name


def column_types(cur, table: ObjName) -> list[tuple[str, str, str | None]]:
    """(列名, 型の表記, 照合順序) を column_id 順に。"""
    cur.execute(
        "SELECT c.name, ty.name, c.max_length, c.precision, c.scale, c.collation_name "
        "FROM sys.columns c JOIN sys.types ty ON ty.user_type_id = c.user_type_id "
        "WHERE c.object_id = OBJECT_ID(?) ORDER BY c.column_id", table.three_part())
    return [(r[0], _type_text(r[1], r[2], r[3], r[4]), r[5]) for r in cur.fetchall()]


def first_type_diff(src_types, dst_types) -> tuple[str, str, str] | None:
    """名前・数・順番が同じ列の並びで、型・長さ・精度・位取り・照合順序が最初に違う列。(列名, 移行元の型, 移行先の型)。
    NULL 可かどうかは見ない。"""
    for (n, st, sc), (_, dt, dc) in zip(src_types, dst_types):
        if st != dt or sc != dc:
            if st == dt:
                return n, f"{st} collate {sc}", f"{dt} collate {dc}"
            return n, st, dt
    return None


def _table_missing(cur, t: Target) -> bool:
    return cur.execute("SELECT OBJECT_ID(?, 'U')", t.dst.three_part()).fetchone()[0] is None


def _missing_outcome(t: Target, dry_run: bool) -> Outcome:
    d = t.dst.display()
    if dry_run:  # 反映も dry-run なら、表はまだ作られていない
        return Outcome("skip", [("WARN", f"{d}：移行先に表がありません（反映が dry-run のときは入替を確かめられません）")])
    return Outcome("error", [("ERROR", f"{d}：移行先に表がありません")])


def _mismatch(src: Server, cur, t: Target, dst_names: list[str]) -> str | None:
    """列の名前・数・順番、型・照合順序が移行元とそろわなければ、その誤りの文。"""
    d = t.dst.display()
    if columns_differ(t.columns, dst_names):
        return f"{d}：移行元と列が違うため入替しません"
    sconn = catalog.connect(src, t.src.db, autocommit=True)
    try:
        src_types = column_types(sconn.cursor(), t.src)
    finally:
        sconn.close()
    diff = first_type_diff(src_types, column_types(cur, t.dst))
    if diff:
        return f"{d}：移行元と列の型が違うため入替しません（{diff[0]}：{diff[1]} → {diff[2]}）"
    return None


def _count(cur, table: str) -> int:
    return int(cur.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def _drop_temp(conn, name: str) -> None:
    try:
        conn.rollback()
        conn.cursor().execute("SET LOCK_TIMEOUT 5000")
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
        conn = catalog.connect(dst, t.dst.db)
        cur = conn.cursor()
        if _table_missing(cur, t):
            return _missing_outcome(t, dry_run)
        cols = _dst_columns(cur, t)
        bad = _mismatch(src, cur, t, [c[0] for c in cols])
        if bad:
            return err(bad)
        conn.rollback()
        cur.execute("SET XACT_ABORT ON; SET NOCOUNT ON;")
        insert_cols = [c[0] for c in cols if not c[1] and not c[2]]
        has_identity = any(c[3] for c in cols)
        _check(cancel)

        backup = Path(folder) / "backup" / f"{t.dst.file_stem()}.bcp"
        backup.parent.mkdir(parents=True, exist_ok=True)
        run_bcp(out_cmd(dst, t.dst, backup), cancel)
        msgs.append(("INFO", f"{d}：退避しました（{backup}）"))
        _check(cancel)

        data = tmpdir / "src.bcp"
        run_bcp(out_cmd(src, t.src, data), cancel)
        _check(cancel)

        cur.execute(f"SELECT TOP 0 * INTO {temp} FROM {t.dst.three_part()}")
        conn.commit()  # 一時表の作成を先に確定し、別接続の bcp が待たされないようにする
        run_bcp(in_cmd(dst, temp, data), cancel)
        _check(cancel)

        before = _count(cur, t.dst.three_part())
        n_src = _count(cur, temp)
        tbl = t.dst.three_part()
        collist = ", ".join(model.quote(c) for c in insert_cols)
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
    except (_Cancel, Cancelled):
        _rollback(conn)
        return err(f"{d}：中止しました（ROLLBACK 済み）")
    except BcpNotFound:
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


def check_table(src: Server, dst: Server, t: Target) -> Outcome:
    """本番の dry-run で、IDENTITY・トリガーのある表の入替の代わりに行う確認。列（名前・数・順番・型）と件数だけを見る。
    bcp も DML も退避もしない。"""
    d = t.dst.display()
    conn = sconn = None
    try:
        conn = catalog.connect(dst, t.dst.db, autocommit=True)
        cur = conn.cursor()
        if _table_missing(cur, t):
            return _missing_outcome(t, True)
        bad = _mismatch(src, cur, t, [c[0] for c in _dst_columns(cur, t)])
        if bad:
            return Outcome("error", [("ERROR", bad)])
        m = _count(cur, t.dst.three_part())
        sconn = catalog.connect(src, t.src.db, autocommit=True)
        n = _count(sconn.cursor(), t.src.three_part())
        return Outcome("skip", [("INFO", f"{d}：確認だけ行いました（移行元 {n} 行・移行先 {m} 行。"
                                         "本番の dry-run のため入替は流しません）")])
    except Exception as e:  # noqa: BLE001 - その表だけ誤りにして次へ
        return Outcome("error", [("ERROR", f"{d}：確認に失敗しました：{e}")])
    finally:
        for c in (sconn, conn):
            if c is not None:
                try:
                    c.close()
                except pyodbc.Error:
                    pass


def _rollback(conn) -> None:
    if conn is not None:
        try:
            conn.rollback()
        except pyodbc.Error:
            pass
