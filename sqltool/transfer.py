"""表のデータの入替：bcp コマンドの組み立てと実行、グローバル一時表を使った 1 表 1 トランザクションの入替。Qt に依存しない。"""

import os
import re
import shutil
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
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


# -N は、文字の列を Unicode で、ほかの列をそのままの形で運ぶ。-n だと char・varchar が端末の OEM コードページを
# 通り、そこに無い文字が黙って別の文字に変わる
def out_cmd(server: Server, obj: ObjName, file: Path) -> list[str]:
    return ["bcp", obj.three_part(), "out", str(file), "-N", "-T", "-S", server.server, *_trust(server)]


def in_cmd(server: Server, temp_table: str, file: Path) -> list[str]:
    return ["bcp", f"tempdb..{temp_table}", "in", str(file), "-N", "-E", "-T", "-S", server.server, *_trust(server)]


def copied_rows(text: str) -> int | None:
    """bcp の出力から、運んだ行数を読む。数字で始まる最後の行がそれ（途中の「1000 行送った」の行も数字で始まる）。
    文は端末の言語で変わるので、数字だけを見る。"""
    found = re.findall(r"^(\d+)\s", text, re.MULTILINE)
    return int(found[-1]) if found else None


def run_bcp(cmd: list[str], cancel: threading.Event) -> int:
    """bcp を動かし、運んだ行数を返す。中止が立てば kill して Cancelled。終了コードが 0 でないか、行数を読めなければ
    BcpError。"""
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
    text = b"".join(chunks).decode("oem", errors="replace")
    if p.returncode != 0:
        tail = "\n".join(text.strip().splitlines()[-20:])
        raise BcpError(tail or f"bcp が終了コード {p.returncode} で終わりました")
    rows = copied_rows(text)
    if rows is None:
        raise BcpError("bcp の出力から行数を読めません")
    return rows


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


_CANCEL_POLL_SEC = 0.1


@contextmanager
def cancellable(cur, cancel: threading.Event):
    """中にいる間、中止が立てば、実行中の文を別スレッドから止めて _Cancel にする。ロックの待ちに上限が無いので、
    これが無いと、待っている間は中止が効かない。COMMIT は包まない（確定したかどうか分からなくなるため）。"""
    done = threading.Event()

    def watch() -> None:
        while not done.wait(_CANCEL_POLL_SEC):
            if cancel.is_set():
                cur.cancel()  # 文が始まる直前だと効かないので、抜けるまで繰り返す

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        yield
    except pyodbc.Error as e:
        if cancel.is_set() and e.args and e.args[0] == "HY008":  # 取り消された文の SQLSTATE
            raise _Cancel() from None
        raise
    finally:
        done.set()
        watcher.join()  # 抜けた後の文（COMMIT など）を止めないよう、見張りの終わりを待つ
    _check(cancel)


def _dst_columns(cur, t: Target) -> list[tuple[str, bool, bool, bool]]:
    """(名前, 計算列か, rowversion か, IDENTITY か) を column_id 順に。計算列と rowversion は INSERT に入れない。"""
    cur.execute(
        "SELECT name, is_computed, CASE WHEN system_type_id = 189 THEN 1 ELSE 0 END, is_identity "
        "FROM sys.columns WHERE object_id = OBJECT_ID(?) ORDER BY column_id", t.dst.three_part())
    return [(r[0], bool(r[1]), bool(r[2]), bool(r[3])) for r in cur.fetchall()]


def column_types(cur, table: ObjName) -> list[tuple[str, str, str | None]]:
    """(列名, 型の表記, 照合順序) を column_id 順に。別名の型は、反映と同じく元の型に展開する。"""
    cur.execute(
        "SELECT c.name, COALESCE(bt.name, ty.name), c.max_length, c.precision, c.scale, c.collation_name "
        "FROM sys.columns c LEFT JOIN sys.types bt ON bt.user_type_id = c.system_type_id "
        "LEFT JOIN sys.types ty ON ty.user_type_id = c.user_type_id "
        "WHERE c.object_id = OBJECT_ID(?) ORDER BY c.column_id", table.three_part())
    rows = cur.fetchall()
    for r in rows:
        if r[1] is None:  # 比べられないまま「同じ」にしない
            raise RuntimeError(f"{table.display()}：{r[0]} の型を読めません")
    return [(r[0], catalog.type_text(r[1], r[2], r[3], r[4]), r[5]) for r in rows]


def first_type_diff(src_types, dst_types) -> tuple[str, str, str] | None:
    """名前・数・順番が同じ列の並びで、型・長さ・精度・位取り・照合順序が最初に違う列。(列名, 移行元の型, 移行先の型)。
    NULL 可かどうかは見ない。"""
    for (n, st, sc), (_, dt, dc) in zip(src_types, dst_types):
        if st != dt or sc != dc:
            if st == dt:
                return n, f"{st} collate {sc}", f"{dt} collate {dc}"
            return n, st, dt
    return None


def _dst_kind(cur, t: Target) -> str | None:
    """移行先が表なら "表"、ビューなら "ビュー"、どちらでもなければ None。"""
    name = t.dst.three_part()
    u, v = cur.execute("SELECT OBJECT_ID(?, 'U'), OBJECT_ID(?, 'V')", name, name).fetchone()
    return "表" if u is not None else "ビュー" if v is not None else None


def _dst_usable(t: Target, kind: str | None) -> bool:
    """移行元が表なら移行先も表だけ。移行元がビューなら、移行先は表かビュー。"""
    return kind == "表" or (kind == "ビュー" and t.kind == "ビュー")


def _missing_outcome(t: Target, dry_run: bool) -> Outcome:
    d = t.dst.display()
    what = "ビュー・表" if t.kind == "ビュー" else "表"
    if dry_run:  # 反映も dry-run なら、表はまだ作られていない
        return Outcome("skip", [("WARN", f"{d}：移行先に{what}がありません（反映が dry-run のときは入替を確かめられません）")])
    return Outcome("error", [("ERROR", f"{d}：移行先に{what}がありません")])


class _ViewColumnsError(Exception):
    pass


def _view_columns(cur, t: Target) -> list[tuple[str, bool, bool, str | None]]:
    """移行先のビューの (列名, INSERT に入れるか, IDENTITY か, 裏の表の 3 部名) を列の順に。
    ビューにだけ権限があるアカウントでも読めるよう、sys.dm_exec_describe_first_result_set を使う。
    計算列・rowversion は is_updateable が 0 なので入れない。IDENTITY も 0 だが、IDENTITY_INSERT で入れる。
    隠し列（権限のあるアカウントで、ビューに無い主キーが返る）は読まない。"""
    cur.execute(
        "SELECT name, is_updateable, is_identity_column, source_database, source_schema, source_table, "
        "error_number, error_message FROM sys.dm_exec_describe_first_result_set(?, NULL, 1) "
        "WHERE is_hidden = 0 OR error_number IS NOT NULL ORDER BY column_ordinal",
        f"SELECT * FROM {t.dst.three_part()}")
    out = []
    for name, upd, ident, sdb, ssch, stbl, errno, errmsg in cur.fetchall():
        if errno is not None:
            raise _ViewColumnsError(errmsg)
        base = None
        if ident and ssch and stbl:
            base = ".".join(model.quote(x) for x in (sdb or t.dst.db, ssch, stbl))
        out.append((name, bool(upd) or bool(ident), bool(ident), base))
    return out


def _set_identity_insert(cur, table: str, on: bool) -> None:
    cur.execute(f"SET IDENTITY_INSERT {table} {'ON' if on else 'OFF'}")


def _identity_problem(cur, d: str, cols: list[tuple[str, bool, bool, str | None]]) -> str | None:
    """移行先のビューに IDENTITY の列があれば、裏の表に IDENTITY_INSERT を試しに掛ける。掛けられなければ誤りの文。
    DELETE より前に呼ぶこと（トランザクションの中で SET が失敗すると、SQL Server はそこまでの DELETE を取り消す）。"""
    idents = [c for c in cols if c[2]]
    if not idents:
        return None
    base = idents[0][3]
    if base is None:
        return f"{d}：IDENTITY 列があるため入替しません（裏の表を特定できません）"
    try:
        _set_identity_insert(cur, base, True)
        _set_identity_insert(cur, base, False)
    except pyodbc.Error as e:
        return f"{d}：IDENTITY 列があるため入替しません（裏の表に IDENTITY_INSERT を掛けられません）：{catalog._driver_message(e)}"
    return None


def _read_view_columns(cur, t: Target) -> tuple[list[tuple[str, bool, bool, str | None]], str | None]:
    """_view_columns と同じ。読めなければ ([], 誤りの文)。"""
    try:
        return _view_columns(cur, t), None
    except (_ViewColumnsError, pyodbc.Error) as e:
        return [], f"{t.dst.display()}：移行先のビューの列を読めません：{catalog._driver_message(e)}"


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


def cascade_problem(conn, dst: Server, t: Target, kind: str) -> tuple[str, str] | None:
    """データ削除の前に、連鎖して消える表が無いことを確かめる。無ければ None。止めるなら ("ERROR", 文)、
    設定（cascade_checked）で確認を省いたなら ("INFO", 文)。見えている連鎖は、設定があっても止める。"""
    d = t.dst.display()
    children = catalog.cascade_children(conn, t.dst if kind == "表" else catalog.view_base(conn, t.dst))
    if children:
        return "ERROR", f"{d}：削除すると {'、'.join(children)} の行も消える（または NULL になる）ため入替しません"
    if children is not None:
        return None
    if dst.cascade_checked:
        return "INFO", f"{d}：連鎖して消える表の確認は、設定（cascade_checked）により省きました"
    return "ERROR", (f"{d}：削除で連鎖して消える表があるか、権限が無く確かめられないため入替しません。DB の管理者に"
                     '無いことを確かめたら、appconfig.json のこのサーバーに "cascade_checked": true を書いてください')


class _Stop(Exception):
    """この表の入替を止める理由（画面に出す文）。"""


class _CommitUnknown(Exception):
    """COMMIT の応答が無く、確定したかどうか分からない。"""


@dataclass
class _Swap:
    """1 つの表（かビュー）の入替。prepare・carry・replace の順に呼ぶ。"""
    src: Server
    dst: Server
    t: Target
    folder: Path
    delete: bool
    dry_run: bool
    cancel: threading.Event
    conn: pyodbc.Connection
    temp: str
    msgs: list[tuple[str, str]]
    insert_cols: list[str] = field(default_factory=list)
    identity_table: str | None = None  # IDENTITY_INSERT を掛ける表。移行先がビューなら、その裏の表
    n_src: int = 0

    def prepare(self, kind: str) -> None:
        """列・型・IDENTITY・連鎖削除を確かめ、一時表を作る。移行先のデータには触らない。"""
        t, d, cur = self.t, self.t.dst.display(), self.conn.cursor()
        if kind == "ビュー":
            vcols, bad = _read_view_columns(cur, t)
            if bad:
                raise _Stop(bad)
            names = [c[0] for c in vcols]
            self.insert_cols = [c[0] for c in vcols if c[1]]
            self.identity_table = next((c[3] for c in vcols if c[2]), None)
        else:
            cols = _dst_columns(cur, t)
            names = [c[0] for c in cols]
            self.insert_cols = [c[0] for c in cols if not c[1] and not c[2]]
            self.identity_table = t.dst.three_part() if any(c[3] for c in cols) else None
        bad = _mismatch(self.src, cur, t, names)
        if not bad and kind == "ビュー":
            bad = _identity_problem(cur, d, vcols)
        if bad:
            raise _Stop(bad)
        if self.delete:
            found = cascade_problem(self.conn, self.dst, t, kind)
            if found and found[0] == "ERROR":
                raise _Stop(found[1])
            if found:
                self.msgs.append(found)
        self.conn.rollback()
        cur.execute("SET XACT_ABORT ON; SET NOCOUNT ON;")
        with cancellable(cur, self.cancel):
            cur.execute(f"SELECT TOP 0 * INTO {self.temp} FROM {t.dst.three_part()}")
        self.conn.commit()  # 一時表の作成を先に確定し、別接続の bcp が待たされないようにする

    def carry(self, tmpdir: Path) -> None:
        """移行元を一時表へ運ぶ。時間が掛かるので、移行先をロックする前に済ませる。"""
        data = tmpdir / "src.bcp"
        sent = run_bcp(out_cmd(self.src, self.t.src, data), self.cancel)
        _check(self.cancel)
        run_bcp(in_cmd(self.dst, self.temp, data), self.cancel)
        _check(self.cancel)
        cur = self.conn.cursor()
        with cancellable(cur, self.cancel):
            self.n_src = _count(cur, self.temp)
        if self.n_src != sent:
            raise _Stop(f"{self.t.dst.display()}：運んだ行数が合いません（移行元 {sent} 行・取り込み {self.n_src} 行）")

    def replace(self) -> None:
        """退避して入れ替える。最初に共有ロックを掛け、確定するまで持つ。掛けないと、退避してから DELETE までの間に
        ほかの人が足した行が、退避に入らないまま消える。"""
        t, d, cur, tbl = self.t, self.t.dst.display(), self.conn.cursor(), self.t.dst.three_part()
        with cancellable(cur, self.cancel):
            before = _count(cur, f"{tbl} WITH (TABLOCK, HOLDLOCK)")
        backup = model.unused_path(Path(self.folder) / "backup" / f"{t.dst.file_stem()}.bcp")
        backup.parent.mkdir(parents=True, exist_ok=True)
        try:
            saved = run_bcp(out_cmd(self.dst, t.dst, backup), self.cancel)
            if saved != before:
                raise _Stop(f"{d}：運んだ行数が合いません（移行先 {before} 行・退避 {saved} 行）")
        except BaseException:
            try:
                backup.unlink(missing_ok=True)  # 途中までの退避を残すと、正しい退避と取り違える
            except OSError:  # ほかのソフトが使っている。止まった本当の理由を隠さない
                self.msgs.append(("WARN", f"{d}：途中までの退避ファイルを消せませんでした。使わずに消してください（{backup}）"))
            raise
        self.msgs.append(("INFO", f"{d}：退避しました（{backup}）"))
        _check(self.cancel)
        collist = ", ".join(model.quote(c) for c in self.insert_cols)
        with cancellable(cur, self.cancel):
            if self.delete:
                cur.execute(f"DELETE FROM {tbl}")
            if self.identity_table:
                _set_identity_insert(cur, self.identity_table, True)
            cur.execute(f"INSERT INTO {tbl} ({collist}) SELECT {collist} FROM {self.temp}")
            if self.identity_table:
                _set_identity_insert(cur, self.identity_table, False)
            after = _count(cur, tbl)
        want = expected_count(self.delete, before, self.n_src)
        if after != want:
            raise _Stop(f"{d}：件数が合いません（期待 {want} 行・実際 {after} 行）")
        self.msgs.append(("INFO", f"{d}：件数の照合 OK（移行元 {self.n_src} 行・移行先 {before} 行 → {after} 行）"))
        if self.dry_run:
            self.conn.rollback()
            self.msgs.append(("DRY", f"{d}：入替できます（dry-run のため ROLLBACK しました）"))
            return
        try:
            self.conn.commit()
        except pyodbc.Error as e:
            raise _CommitUnknown(e) from e
        self.msgs.append(("INFO", f"{d}：入替しました"))


def swap_table(src: Server, dst: Server, t: Target, folder: Path, delete: bool,
               dry_run: bool, cancel: threading.Event) -> Outcome:
    d = t.dst.display()
    msgs: list[tuple[str, str]] = []

    def err(text: str) -> Outcome:
        _rollback(conn)
        msgs.append(("ERROR", text))
        return Outcome("error", msgs)

    tmpdir = Path(tempfile.mkdtemp(prefix="sqltool_swap_"))
    temp = temp_name(t.dst)
    conn = None
    try:
        conn = catalog.connect(dst, t.dst.db)
        kind = _dst_kind(conn.cursor(), t)
        if not _dst_usable(t, kind):
            return _missing_outcome(t, dry_run)
        swap = _Swap(src, dst, t, folder, delete, dry_run, cancel, conn, temp, msgs)
        swap.prepare(kind)
        swap.carry(tmpdir)
        swap.replace()
        return Outcome("ok", msgs)
    except _Stop as e:
        return err(str(e))
    except _CommitUnknown as e:
        return err(f"{d}：確定したかどうか分かりません。移行先の件数を確かめてください：{e}")
    except (_Cancel, Cancelled):
        return err(f"{d}：中止しました（ROLLBACK 済み）")
    except BcpNotFound:
        return err(f"{d}：bcp が見つかりません（SQL Server のコマンドラインツールを入れてください）")
    except Exception as e:  # noqa: BLE001 - どんな失敗でもその表だけ戻して次へ
        return err(f"{d}：入替に失敗しました（ROLLBACK しました）：{e}")
    finally:
        if conn is not None:
            _drop_temp(conn, temp)
            try:
                conn.close()
            except pyodbc.Error:
                pass
        shutil.rmtree(tmpdir, ignore_errors=True)


def check_table(src: Server, dst: Server, t: Target, delete: bool, cancel: threading.Event) -> Outcome:
    """本番の dry-run で、流せない入替の代わりに行う確認。移行先があるか、列（名前・数・順番・型）、件数、
    （データ削除ありなら）連鎖して消える表を見る。
    bcp も DML も退避もしない。"""
    d = t.dst.display()
    conn = sconn = None
    try:
        conn = catalog.connect(dst, t.dst.db, autocommit=True)
        cur = conn.cursor()
        kind = _dst_kind(cur, t)
        if not _dst_usable(t, kind):
            return _missing_outcome(t, True)
        bad = _mismatch(src, cur, t, [c[0] for c in _dst_columns(cur, t)])
        if not bad and kind == "ビュー":
            # 本実行で IDENTITY のために止まるなら、dry-run の確認でも同じ誤りを出す（試し掛けはデータを動かさない）
            vcols, bad = _read_view_columns(cur, t)
            bad = bad or _identity_problem(cur, d, vcols)
        if bad:
            return Outcome("error", [("ERROR", bad)])
        found = cascade_problem(conn, dst, t, kind) if delete else None
        if found and found[0] == "ERROR":
            return Outcome("error", [found])
        with cancellable(cur, cancel):
            m = _count(cur, t.dst.three_part())
        sconn = catalog.connect(src, t.src.db, autocommit=True)
        scur = sconn.cursor()
        with cancellable(scur, cancel):
            n = _count(scur, t.src.three_part())
        return Outcome("skip", ([found] if found else []) + [("INFO", f"{d}：確認だけ行いました（移行元 {n} 行・移行先 {m} 行。"
                                         "本番の dry-run のため入替は流しません）")])
    except _Cancel:
        return Outcome("error", [("ERROR", f"{d}：中止しました")])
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
