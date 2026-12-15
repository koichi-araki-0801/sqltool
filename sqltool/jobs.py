"""仕事の流れ：対象の確認（プレビュー）と、抽出・反映・入替の段取りと実行。Qt に依存しない。"""

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pyodbc

from sqltool import apply, catalog, model, transfer
from sqltool.catalog import Target
from sqltool.model import Server, TargetRow


# ---- runner ----------------------------------------------------------------
# 選んだ操作を対象ごとに順に流す。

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


# ---- jobs ------------------------------------------------------------------
# 画面から頼まれる 2 つの仕事（対象の確認・実行）。Qt に頼らず、別のスレッドで呼ばれる。
# ログは log(kind, msg) で返す。接続は connect(server, database) で作り、仕事の終わりに閉じる。

Log = Callable[[str, str], None]
CYCLE_WARN = "依存の順番を決められないため、入力の順で流します"
NO_TARGETS = "対象がありません"


def _quiet(kind: str, msg: str) -> None:
    pass


def parse_rows(raw: list, log: Log) -> tuple[list[TargetRow], int]:
    """画面の行（[移行元, 移行先, 前方一致]）を TargetRow にする。空の行は飛ばす。
    名前の誤りは ERROR で 1 行ずつ出し、(正しい行, 誤りの行の数) を返す。行の番号は画面の表のまま。"""
    out: list[TargetRow] = []
    filled = 0
    for n, r in enumerate(raw or [], 1):
        cells = list(r) + ["", "", False]
        src, dst = str(cells[0] or "").strip(), str(cells[1] or "").strip()
        if not src and not dst:
            continue
        filled += 1
        row = TargetRow(src, dst, cells[2] is True)
        errors = model.validate([row])
        if errors:
            for e in errors:
                log("ERROR", f"{n} 行目" + e.removeprefix("1 行目"))
            continue
        out.append(row)
    if not filled:
        log("WARN", NO_TARGETS)
    return out, filled - len(out)


class Conns:
    """仕事の間だけ使う接続。(側, DB) ごとに 1 本。読むだけなので autocommit にする。"""

    def __init__(self, connect, src: Server, dst: Server):
        self._connect, self._servers, self._conns = connect, {"src": src, "dst": dst}, {}

    def get(self, side: str, database: str):
        key = (side, database)
        if key not in self._conns:
            self._conns[key] = self._connect(self._servers[side], database, autocommit=True)
        return self._conns[key]

    def close(self) -> None:
        for c in self._conns.values():
            try:
                c.close()
            except Exception:  # noqa: BLE001
                pass
        self._conns.clear()


def resolve_ordered(conns: Conns, rows: list[TargetRow], log: Log, order: bool) -> tuple[list[Target], int]:
    """行をオブジェクトに解決し、表→関数→ビュー→プロシージャ→トリガーの順に並べる。order のときだけ依存
    （sys.sql_expression_dependencies）も読んで依存の順にする。順番が効くのはスクリプト反映だけなので、
    ほかでは読まない（読む権限が無い環境もある）。解決できない行は ERROR で出す。(対象, 誤りの数) を返す。"""
    targets, errors = catalog.resolve(lambda d: conns.get("src", d), rows)
    for e in errors:
        log("ERROR", e)
    if not targets:
        return [], len(errors)
    deps: dict = {}
    by_db: dict[str, list[int]] = {}
    for t in targets:
        by_db.setdefault(t.src.db, []).append(t.object_id)
    for database, ids in (by_db.items() if order else ()):
        try:
            deps.update(catalog.load_dependencies(conns.get("src", database), ids))
        except pyodbc.Error as e:
            # 依存の表（sys.sql_expression_dependencies）を読む権限が無い環境がある。順番は便宜なので、止めずに入力の順で流す
            log("WARN", f"{database}：依存関係を読めないため、この DB のオブジェクトは種類の順（表→関数→ビュー→プロシージャ→トリガー）と入力の順で流します：{catalog._driver_message(e)}")
    ordered, cycle = catalog.order_by_dependencies(targets, deps)
    if cycle:
        log("WARN", CYCLE_WARN)
    return ordered, len(errors)


def dst_columns(conn, t: Target) -> list[str]:
    cur = conn.cursor()
    cur.execute("SELECT name FROM sys.columns WHERE object_id = OBJECT_ID(?) ORDER BY column_id", t.dst.three_part())
    return [r[0] for r in cur.fetchall()]


def types_differ(sconn, dconn, t: Target) -> bool:
    """入替と同じ決まりで、列の型・長さ・照合順序が違うか（列の名前・数・順番はそろっている前提）。"""
    return transfer.first_type_diff(transfer.column_types(sconn.cursor(), t.src),
                                transfer.column_types(dconn.cursor(), t.dst)) is not None


def _diff(src_text: str, dst_text: str | None, diff: str) -> list[str]:
    if diff == "同じ":
        return ["  （差分はありません）"]
    if diff == "新規":
        return ["+ " + line for line in model.normalize(src_text).split("\n")]
    return model.diff_lines(dst_text or "", src_text)


@dataclass
class PreviewResult:
    ok: bool
    error: str = ""
    items: list[dict] = field(default_factory=list)
    diffs: list[list[str]] = field(default_factory=list)

    def to_qml(self) -> dict:
        return {"ok": self.ok, "error": self.error, "items": self.items}


def _base_item(src: Server, dst: Server, t: Target) -> dict:
    is_table = t.kind == "表"
    return {"src": f"{src.server} : {t.src.display()}", "dst": f"{dst.server} : {t.dst.display()}",
            "kind": t.kind, "rows": t.rows if is_table and t.rows is not None else -1,
            "diff": "", "columnsDiffer": False, "tableDiffers": False, "identity": is_table and t.has_identity,
            "large": False, "missingPrincipals": [], "error": ""}


def _item(conns: Conns, src: Server, dst: Server, t: Target, limit: int) -> tuple[dict, list[str]]:
    item = _base_item(src, dst, t)
    item["large"] = bool(large_tables([t], limit))
    sconn = conns.get("src", t.src.db)
    src_text = catalog.script_for(sconn, t)
    dconn = conns.get("dst", t.dst.db)
    dst_text = apply.current_script(dconn, t)
    cmp = apply.compare(sconn, dconn, t)  # 「同じ」かどうかは反映と同じ決まりで決める
    item["diff"] = cmp.diff
    item["tableDiffers"] = t.kind == "表" and cmp.definition_differs
    if t.kind == "表" and dst_text is not None:
        item["columnsDiffer"] = (transfer.columns_differ(t.columns, dst_columns(dconn, t))
                                 or types_differ(sconn, dconn, t))
    # 新規でも反映で GRANT するので、移行先の DB にいない相手は数える
    item["missingPrincipals"] = apply.missing_principals(dconn, catalog.permissions(sconn, t))
    return item, _diff(src_text, dst_text, item["diff"])


def preview(connect, src: Server, dst: Server, raw_rows: list, limit: int, log: Log) -> PreviewResult:
    rows, _ = parse_rows(raw_rows, log)
    if not rows:
        return PreviewResult(False, NO_TARGETS)
    conns = Conns(connect, src, dst)
    try:
        targets, _ = resolve_ordered(conns, rows, log, order=False)
        if not targets:
            return PreviewResult(False, NO_TARGETS)
        res = PreviewResult(True)
        for t in targets:
            try:
                item, lines = _item(conns, src, dst, t, limit)
            except Exception as e:  # noqa: BLE001 - そのオブジェクトだけ誤りにして続ける
                item = dict(_base_item(src, dst, t), error=str(e))
                lines = []
                log("ERROR", f"{t.src.display()}：対象の確認に失敗しました：{e}")
            res.items.append(item)
            res.diffs.append(lines)
        log("INFO", f"対象の確認：{len(res.items)} 件")
        return res
    finally:
        conns.close()


@dataclass
class StartResult:
    summary: Summary | None = None
    large: tuple[int, int] | None = None  # (表の数, 上限)。実行の前に確かめ直す


def _op_names(ops: Ops) -> str:
    names = []
    if ops.extract:
        names.append("スクリプト抽出")
    if ops.apply:
        names.append("スクリプト反映")
    if ops.swap:
        names.append("データ入替" + ("（データ削除あり）" if ops.delete else ""))
    return " → ".join(names)


def start(connect, src: Server, dst: Server, raw_rows: list, ops: Ops, out_dir: Path, limit: int,
          confirm_large: bool, log: Log, progress, cancel) -> StartResult:
    # 大きい表の確かめ直し（confirm_large）は 2 回目なので、名前の誤りや計画の WARN は 1 回目に出してある
    early = _quiet if confirm_large else log
    rows, rejected = parse_rows(raw_rows, early)
    if not rows:
        return StartResult()
    conns = Conns(connect, src, dst)
    try:
        targets, unresolved = resolve_ordered(conns, rows, early, order=ops.apply)
    finally:
        conns.close()
    if not targets:
        return StartResult()
    steps, warns = plan_steps(targets, ops, dst, src=src)
    for kind, msg in warns:
        early(kind, msg)
    if not confirm_large:
        big = large_tables([s.target for s in steps if s.op == "入替"], limit)
        if big:
            return StartResult(large=(len(big), limit))
    log("INFO", f"実行：{_op_names(ops)}{'（dry-run）' if ops.dry_run else ''}"
                f"　移行元 {src.server} → 移行先 {dst.server}")
    return StartResult(summary=run(src, dst, steps, ops, out_dir, log, progress, cancel,
                                          unresolved=rejected + unresolved))
