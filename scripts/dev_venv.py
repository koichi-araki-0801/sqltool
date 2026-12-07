"""開発用の .venv の鮮度を判定する。

setup_dev.py が導入にすべて成功したあと、`.venv\\sqltool-setup.json`（stamp）に
requirements.txt と dev-requirements.txt のダイジェストを書く。run.bat・build.bat は
`--check` で今のファイルと突き合わせ、ずれていれば setup-dev.bat のやり直しを求めて止まる。

ダイジェストは、コメント行・空行・行内コメント・前後の空白を除き、行を並べ替えてから取る
（python-tools の scripts/lib/dev_venv.py と同じ規則）。コメントや改行コード、行の順序だけを
直したときに作り直しを求めないため。版を変えれば必ず変わる。

標準ライブラリだけを使う（.venv の外の Python からも動かすため）。

使い方: .venv\\Scripts\\python.exe scripts\\dev_venv.py --check
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS: tuple[str, ...] = ("requirements.txt", "dev-requirements.txt")
STAMP_NAME = "sqltool-setup.json"
_INLINE_COMMENT = re.compile(r"\s+#.*$")


def normalized_lines(text: str) -> list[str]:
    """コメント行・空行・行内コメント・前後の空白を除いた行を、並べ替えて返す。"""
    lines = []
    for raw in text.splitlines():
        line = _INLINE_COMMENT.sub("", raw).strip()
        if line and not line.startswith("#"):
            lines.append(line)
    return sorted(lines)


def file_digest(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return hashlib.sha256("\n".join(normalized_lines(text)).encode("utf-8")).hexdigest()


def current_digests(root: Path) -> dict[str, str]:
    return {name: file_digest(root / name) for name in REQUIREMENTS}


def stamp_path(root: Path) -> Path:
    return root / ".venv" / STAMP_NAME


def check(root: Path) -> str | None:
    """最新なら None。古ければ利用者向けの文を返す。"""
    redo = "setup-dev.bat を実行してください。"
    if not (root / ".venv").is_dir():
        return f".venv がありません。{redo}"
    try:
        stamp = json.loads(stamp_path(root).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return f".venv の導入が済んでいません。{redo}"
    except (OSError, ValueError):
        return f".venv の記録（{STAMP_NAME}）を読めません。{redo}"
    current = current_digests(root)
    if not isinstance(stamp, dict) or any(stamp.get(k) != v for k, v in current.items()):
        return f"requirements が .venv を作ったときから変わっています。{redo}"
    return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="開発用の .venv の鮮度を確かめる")
    p.add_argument("--check", action="store_true", required=True)
    p.parse_args(argv)
    message = check(ROOT)
    if message:
        print(f"[エラー] {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
