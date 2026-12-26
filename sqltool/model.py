"""値と名前の扱い：オブジェクト名、SQL テキスト、設定（appconfig.json）、対象の行（Excel）、ログのファイル。Qt に依存しない。"""

import difflib
import getpass
import json
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook


# ---- names -----------------------------------------------------------------

_MSG = "名前は DB.スキーマ.オブジェクト で書いてください"
_MSG_TWO = "名前は DB.スキーマ.オブジェクト で書いてください（スキーマを省くときは DB..オブジェクト）"
_BAD_FILE_CHARS = re.compile(r'[\/:*?"<>|]')


def quote(ident: str) -> str:
    return "[" + ident.replace("]", "]]") + "]"


@dataclass(frozen=True)
class ObjName:
    db: str
    schema: str
    name: str

    def three_part(self) -> str:
        return f"{quote(self.db)}.{quote(self.schema)}.{quote(self.name)}"

    def two_part(self) -> str:
        return f"{quote(self.schema)}.{quote(self.name)}"

    def display(self) -> str:
        return f"{self.db}.{self.schema}.{self.name}"

    def key(self) -> tuple[str, str, str]:
        """同じオブジェクトかを比べる値。大文字と小文字は区別しない。"""
        return self.db.casefold(), self.schema.casefold(), self.name.casefold()

    def file_stem(self) -> str:
        return _BAD_FILE_CHARS.sub("_", self.display())


def unused_path(path: Path) -> Path:
    """まだ無いファイル名。あれば _2、_3… を付ける。退避や抽出を、後の行のもので上書きしないため。"""
    out, n = path, 1
    while out.exists():
        n += 1
        out = path.with_name(f"{path.stem}_{n}{path.suffix}")
    return out


def _finish(chars: list[tuple[str, bool]], bracketed: bool) -> str:
    """角かっこの外の前後の空白だけを落とす。角かっこの中は残す。"""
    while chars and not chars[0][1] and chars[0][0].isspace():
        chars.pop(0)
    while chars and not chars[-1][1] and chars[-1][0].isspace():
        chars.pop()
    if bracketed and not chars:
        raise ValueError(_MSG)
    return "".join(c for c, _ in chars)


def _split(s: str) -> list[str]:
    """角かっこの外の点で分け、各部の角かっこを外す。"""
    parts: list[str] = []
    cur: list[tuple[str, bool]] = []
    bracketed = False
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == "[":
            bracketed = True
            i += 1
            while i < n:
                if s[i] == "]":
                    if i + 1 < n and s[i + 1] == "]":
                        cur.append(("]", True))
                        i += 2
                        continue
                    break
                cur.append((s[i], True))
                i += 1
            else:
                raise ValueError(_MSG)
            i += 1
        elif c == ".":
            parts.append(_finish(cur, bracketed))
            cur, bracketed = [], False
            i += 1
        else:
            cur.append((c, False))
            i += 1
    parts.append(_finish(cur, bracketed))
    return parts


def parse_name(s: str) -> ObjName:
    parts = _split(s or "")
    if len(parts) == 2:  # DB.名前 と スキーマ.名前 を見分けられないので、推し量らない
        raise ValueError(_MSG_TWO)
    if len(parts) != 3 or not parts[0] or not parts[2]:
        raise ValueError(_MSG)
    return ObjName(parts[0], parts[1] or "dbo", parts[2])


def like_prefix(s: str) -> str:
    """LIKE の前方一致パターン。[ % _ をエスケープし、末尾に % を付ける。"""
    esc = s.replace("[", "[[]").replace("%", "[%]").replace("_", "[_]")
    return esc + "%"


# ---- sqltext ---------------------------------------------------------------

_GO = re.compile(r"^[ \t]*go[ \t]*$", re.IGNORECASE)


def split_batches(sql: str) -> list[str]:
    batches: list[str] = []
    cur: list[str] = []

    def flush() -> None:
        lines = list(cur)
        cur.clear()
        while lines and not lines[0].strip():
            lines.pop(0)
        while lines and not lines[-1].strip():
            lines.pop()
        if lines:
            batches.append("\n".join(lines))

    for line in sql.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if _GO.match(line):
            flush()
        else:
            cur.append(line)
    flush()
    return batches


def normalize(sql: str) -> str:
    text = sql.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).rstrip("\n")


def compare_text(src: str, dst: str | None) -> str:
    if dst is None:
        return "新規"
    return "同じ" if normalize(src) == normalize(dst) else "違う"


def diff_lines(dst: str, src: str) -> list[str]:
    a = normalize(dst).split("\n") if dst.strip() else []
    b = normalize(src).split("\n") if src.strip() else []
    return [line for line in difflib.ndiff(a, b) if not line.startswith("? ")]


# ---- config ----------------------------------------------------------------

class ConfigError(Exception):
    pass


@dataclass
class Server:
    server: str
    production: bool = False
    trust_server_certificate: bool = False
    # 行を消すと連鎖して消える表が無いことを、管理者に確かめてある（ツールの権限では確かめられないとき用）
    cascade_checked: bool = False


@dataclass
class AppConfig:
    sources: list[Server] = field(default_factory=list)
    targets: list[Server] = field(default_factory=list)


def _bool(d: dict, key: str, where: str, path: Path) -> bool:
    v = d.get(key, False)
    if not isinstance(v, bool):
        raise ConfigError(f"{path.name} の {where} の {key} は true か false で書いてください")
    return v


def _servers(data: dict, key: str, path: Path) -> list[Server]:
    items = data.get(key, [])
    if not isinstance(items, list):
        raise ConfigError(f"{path.name} の {key} は配列で書いてください")
    out = []
    for i, d in enumerate(items):
        where = f"{key}[{i}]"
        if not isinstance(d, dict):
            raise ConfigError(f"{path.name} の {where} はオブジェクトで書いてください")
        server = d.get("server")
        if not isinstance(server, str) or not server.strip():
            raise ConfigError(f"{path.name} の {where} に server（空でない文字列）がありません")
        out.append(Server(
            server=server,
            production=_bool(d, "production", where, path),
            trust_server_certificate=_bool(d, "trust_server_certificate", where, path),
            cascade_checked=_bool(d, "cascade_checked", where, path),
        ))
    return out


def load_config(path: Path) -> AppConfig:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as e:
        raise ConfigError(f"{path.name} を読めません: {e}") from e
    except ValueError as e:
        raise ConfigError(f"{path.name} の JSON が正しくありません: {e}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name} の形が正しくありません（最上位はオブジェクト）")
    return AppConfig(
        sources=_servers(data, "sources", path),
        targets=_servers(data, "targets", path),
    )


# ---- rows ------------------------------------------------------------------

_HEADERS = ["移行元（DB.スキーマ.オブジェクト）", "移行先（省略時は移行元と同じ名前）", "前方一致（○）"]
_TRUE = {"○", "〇", "◯", "1", "TRUE", "Y", "YES"}  # 日本語入力の「まる」は、○（記号）のほかに 〇・◯ も出る
_FALSE = {"", "×", "0", "FALSE", "N", "NO"}


@dataclass
class TargetRow:
    src: str
    dst: str = ""
    prefix: bool = False


def _text(v) -> str:
    return "" if v is None else str(v).strip()


def _prefix_mark(v, line: int) -> bool:
    mark = _text(v)
    if mark.upper() in _TRUE:
        return True
    if mark.upper() in _FALSE:
        return False
    raise ValueError(f"{line} 行目：前方一致の印「{mark}」を読めません（○ か空欄にしてください）")


def read_excel(path: Path) -> list[TargetRow]:
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        out = []
        for line, row in enumerate(ws.iter_rows(min_row=2, max_col=3, values_only=True), 2):
            cells = list(row) + [None] * (3 - len(row))
            src, dst = _text(cells[0]), _text(cells[1])
            if not src and not dst:
                continue
            out.append(TargetRow(src, dst, _prefix_mark(cells[2], line)))
        return out
    finally:
        wb.close()


def write_excel(path: Path, rows: list[TargetRow]) -> None:
    """見出しと rows を書く。rows が空なら見出しだけ。"""
    wb = Workbook()
    ws = wb.active
    ws.append(_HEADERS)
    for r in rows:
        ws.append([r.src, r.dst, "○" if r.prefix else ""])
    for col, w in zip("ABC", (40, 40, 14)):
        ws.column_dimensions[col].width = w
    wb.save(path)


def write_template(path: Path) -> None:
    """ひな形：見出しと見本の 1 行。"""
    write_excel(path, [TargetRow("TrustDB.dbo.usp_Fee")])


def validate(rows: list[TargetRow]) -> list[str]:
    errors = []
    for n, r in enumerate(rows, 1):
        if not r.src.strip():
            errors.append(f"{n} 行目：移行元の名前を入れてください（移行先は省略できます）")
            continue
        for name in (r.src, r.dst):
            if not name.strip():
                continue
            try:
                parse_name(name)
            except ValueError as e:
                errors.append(f"{n} 行目：{e}")
                break
    return errors


# ---- logfile ---------------------------------------------------------------

class LogFile:
    def __init__(self, folder: Path):
        self._folder = Path(folder)
        self._lock = threading.Lock()
        self._started = False

    @property
    def folder(self) -> Path:
        """今書いている場所（書けずに LOCALAPPDATA へ替えたあとはそちら）。"""
        return self._folder

    def _append(self, line: str) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        path = self._folder / f"{datetime.now():%Y%m%d}.log"
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(line + "\n")

    def _line(self, kind: str, msg: str) -> str:
        return f"{datetime.now():%H:%M:%S} [{kind}] {msg}"

    def write(self, kind: str, msg: str) -> None:
        with self._lock:
            try:
                pending = []
                if not self._started:
                    user = os.environ.get("USERNAME") or getpass.getuser()
                    pending.append(self._line("INFO", f"利用者：{user}"))
                pending.append(self._line(kind, msg))
                self._started = True
                self._flush(pending)
            except Exception:  # noqa: BLE001 - ログで本体を止めない
                return

    def _flush(self, pending: list[str]) -> None:
        # 書けた行は pending から外す。替えた先では残りだけを書く（利用者の行を二重にしない）
        try:
            while pending:
                self._append(pending[0])
                pending.pop(0)
        except OSError:
            base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
            self._folder = Path(base) / "sqltool" / "logs"
            while pending:
                self._append(pending[0])
                pending.pop(0)
