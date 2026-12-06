"""オブジェクト名（DB.スキーマ.オブジェクト）の解析と整形。"""
import re
from dataclasses import dataclass

_MSG = "名前は DB.スキーマ.オブジェクト で書いてください"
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

    def file_stem(self) -> str:
        return _BAD_FILE_CHARS.sub("_", self.display())


def unbracket(s: str) -> str:
    """表示用。角かっこを外し、]] は ] に戻す。"""
    return re.sub(
        r"\[((?:[^\]]|\]\])*)\]",
        lambda m: m.group(1).replace("]]", "]"),
        s or "",
    ).strip()


def _split(s: str) -> list[str]:
    """角かっこの外の点で分け、各部の角かっこを外す。"""
    parts: list[str] = []
    cur: list[str] = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == "[":
            i += 1
            while i < n:
                if s[i] == "]":
                    if i + 1 < n and s[i + 1] == "]":
                        cur.append("]")
                        i += 2
                        continue
                    break
                cur.append(s[i])
                i += 1
            else:
                raise ValueError(_MSG)
            i += 1
        elif c == ".":
            parts.append("".join(cur))
            cur = []
            i += 1
        else:
            cur.append(c)
            i += 1
    parts.append("".join(cur))
    return [p.strip() for p in parts]


def parse_name(s: str) -> ObjName:
    parts = _split((s or "").strip())
    if len(parts) == 2:
        parts = [parts[0], "dbo", parts[1]]
    if len(parts) != 3 or not parts[0] or not parts[2]:
        raise ValueError(_MSG)
    return ObjName(parts[0], parts[1] or "dbo", parts[2])


def like_prefix(s: str) -> str:
    """LIKE の前方一致パターン。[ % _ をエスケープし、末尾に % を付ける。"""
    esc = s.replace("[", "[[]").replace("%", "[%]").replace("_", "[_]")
    return esc + "%"
