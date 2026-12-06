"""SQL テキストの区切り・正規化・差分。"""
import difflib
import re

_GO = re.compile(r"^[ \t]*go[ \t]*$", re.IGNORECASE)


def split_batches(sql: str) -> list[str]:
    batches: list[str] = []
    cur: list[str] = []

    def flush() -> None:
        text = "\n".join(cur).strip("\n")
        if text.strip():
            batches.append(text)
        cur.clear()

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


def compare(src: str, dst: str | None) -> str:
    if dst is None:
        return "新規"
    return "同じ" if normalize(src) == normalize(dst) else "違う"


def diff_lines(dst: str, src: str) -> list[str]:
    a = normalize(dst).split("\n")
    b = normalize(src).split("\n")
    return [line for line in difflib.ndiff(a, b) if not line.startswith("? ")]
