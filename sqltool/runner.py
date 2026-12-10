"""選んだ操作を対象ごとに順に流す。"""
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqltool import apply, catalog, transfer
from sqltool.catalog import Target
from sqltool.model import Server


@dataclass
class Ops:
    extract: bool
    apply: bool
    swap: bool
    delete: bool
    dry_run: bool


@dataclass
class Step:
    op: str  # "抽出"・"反映"・"入替"・"確認"（本番の dry-run で入替の代わりに列と件数だけを確かめる）
    target: Target


@dataclass
class Summary:
    ok: int
    error: int
    skip: int
    total: int
    cancelled: bool


def _same_server(a: Server, b: Server) -> bool:
    return a.server.strip().casefold() == b.server.strip().casefold()


def plan_steps(targets: list[Target], ops: Ops, dst: Server, *,
               src: Server | None = None) -> tuple[list[Step], list[tuple[str, str]]]:
    steps: list[Step] = []
    warns: list[tuple[str, str]] = []
    for t in targets:
        if ops.extract:
            steps.append(Step("抽出", t))
        if ops.apply:
            steps.append(Step("反映", t))
        if not ops.swap:
            continue
        if t.kind != "表":
            warns.append(("WARN", f"{t.src.display()}：{t.kind}のため入替を飛ばします"))
        elif src is not None and _same_server(src, dst) and t.src == t.dst:
            warns.append(("WARN", f"{t.dst.display()}：移行元と移行先が同じ表です"))
        elif ops.dry_run and dst.production and (t.has_identity or t.has_trigger):
            warns.append(("WARN", f"{t.dst.display()}：本番では IDENTITY・トリガーのある表の入替は dry-run で流しません"
                                  "（IDENTITY の現在値が戻らず、トリガーの外への処理も消えないため）"))
            steps.append(Step("確認", t))  # 代わりに列と件数の確認だけを行う（8.6）
        else:
            if ops.dry_run and t.has_identity:
                warns.append(("WARN", f"{t.dst.display()}：dry-run でも IDENTITY の現在値は進みます"))
            steps.append(Step("入替", t))
    return steps, warns


def large_tables(targets: list[Target], limit: int) -> list[Target]:
    return [t for t in targets if t.kind == "表" and (t.rows or 0) > limit]


def _run_folder(out_dir: Path) -> Path:
    base = f"{datetime.now():%Y%m%d_%H%M%S}"
    folder, n = Path(out_dir) / base, 1
    while folder.exists():
        n += 1
        folder = Path(out_dir) / f"{base}_{n}"
    folder.mkdir(parents=True)
    return folder


def run(cfg_src: Server, cfg_dst: Server, steps: list[Step], ops: Ops, out_dir: Path,
        log: Callable[[str, str], None], progress: Callable[[int, int, str], None],
        cancel: threading.Event, unresolved: int = 0) -> Summary:
    """unresolved は、名前の誤りや移行元に見つからないなどで手順にできなかった行の数。最後の集計に出す。"""
    folder = _run_folder(out_dir)
    log("INFO", f"出力先：{folder}")
    conns: dict[tuple[str, str], object] = {}

    def conn_for(side: str, server: Server, database: str):
        key = (side, database)
        if key not in conns:
            conns[key] = catalog.connect(server, database, autocommit=(side == "src"))  # 移行元は読むだけ
        return conns[key]

    ok = error = skip = done = 0
    total = len(steps)
    failed_apply: set[int] = set()
    cancelled = False
    try:
        for step in steps:
            if cancel.is_set():
                cancelled = True
                break
            t = step.target
            progress(done, total, f"{step.op} {t.src.display()}")
            try:
                if step.op in ("入替", "確認") and id(t) in failed_apply:
                    log("WARN", f"{t.dst.display()}：反映に失敗したため入替を飛ばします")
                    status = "skip"
                elif step.op == "抽出":
                    text = catalog.script_for(conn_for("src", cfg_src, t.src.db), t)
                    path = catalog.write_extract(folder, t, text)
                    log("INFO", f"{t.src.display()}：抽出しました（{path}）")
                    status = "ok"
                else:
                    if step.op == "反映":
                        out = apply.apply_object(conn_for("src", cfg_src, t.src.db),
                                                 conn_for("dst", cfg_dst, t.dst.db), t, folder, ops.dry_run)
                    elif step.op == "確認":
                        out = transfer.check_table(cfg_src, cfg_dst, t)
                    else:
                        out = transfer.swap_table(cfg_src, cfg_dst, t, folder, ops.delete, ops.dry_run, cancel)
                    for kind, msg in out.messages:
                        log(kind, msg)
                    status = out.status
                    if step.op == "反映" and status == "error":
                        failed_apply.add(id(t))
            except Exception as e:  # noqa: BLE001 - 失敗は記録して次の手順へ
                log("ERROR", f"{t.src.display()}：{step.op}に失敗しました：{e}")
                status = "error"
                if step.op == "反映":
                    failed_apply.add(id(t))
            if status == "ok":
                ok += 1
            elif status == "error":
                error += 1
            else:
                skip += 1
            done += 1
        if cancel.is_set():
            cancelled = True
        progress(done, total, "")
    finally:
        for c in conns.values():
            try:
                c.close()
            except Exception:  # noqa: BLE001
                pass
    extra = f"・解決できなかった行 {unresolved}" if unresolved > 0 else ""
    tail = f"成功 {ok} ・失敗 {error} ・飛ばし {skip}{extra}（全 {total} 手順）"
    if cancelled:
        log("WARN", f"中止しました：{tail}")
    else:
        log("WARN" if error or unresolved > 0 else "INFO", f"完了：{tail}")
    return Summary(ok, error, skip, total, cancelled)
