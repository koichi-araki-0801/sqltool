"""開発用の .venv を作る（setup-dev.bat から呼ぶ）。

1. 基になる Python（`py -3.13`、無ければ PATH の `python`）が 3.13 系であることを確かめる。
2. .venv が最新（dev_venv.check が通る）なら何もしない。`--clean` なら必ず作り直す。
3. .venv を消して作り直し、requirements.txt と dev-requirements.txt を pip で入れる
   （上書きで入れ直すと、requirements から消した依存が残るため）。
4. 導入がすべて通ったら stamp を書く。

標準ライブラリだけを使う。
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dev_venv  # noqa: E402

ROOT = dev_venv.ROOT
VENV = ROOT / ".venv"


def find_base_python() -> list[str]:
    """`py -3.13` が動けばそれを、無ければ PATH の `python` を返す。"""
    if shutil.which("py"):
        r = subprocess.run(["py", "-3.13", "-c", "pass"], capture_output=True)
        if r.returncode == 0:
            return ["py", "-3.13"]
    return ["python"]


def python_version(cmd: list[str]) -> tuple[int, int]:
    out = subprocess.run([*cmd, "-c", "import sys; print(sys.version_info[0], sys.version_info[1])"],
                         capture_output=True, text=True, check=True).stdout.split()
    return int(out[0]), int(out[1])


def require_313(cmd: list[str]) -> None:
    try:
        major, minor = python_version(cmd)
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit(f"Python 3.13 が要ります（{' '.join(cmd)} を起動できません）")
    if (major, minor) != (3, 13):
        raise SystemExit(f"Python 3.13 が要ります（見つかったのは {major}.{minor}）")


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="開発用の .venv を作る")
    p.add_argument("--clean", action="store_true", help="最新でも作り直す")
    args = p.parse_args(argv)
    base = find_base_python()
    require_313(base)
    if not args.clean and dev_venv.check(ROOT) is None:
        print(".venv は最新です（導入を省きます）")
        return 0
    # 先に記録を消す。消す途中で失敗しても（起動中のアプリが DLL を掴んでいるときなど）、
    # 中身が欠けた .venv が「最新」と判定されないようにするため。
    dev_venv.stamp_path(ROOT).unlink(missing_ok=True)
    if VENV.exists():
        try:
            shutil.rmtree(VENV)
        except OSError as e:
            print(f"[エラー] .venv を消せません（{e}）。.venv の Python を使っているアプリや窓を閉じてから、"
                  "もう一度流してください。", file=sys.stderr)
            return 1
    try:
        run([*base, "-m", "venv", str(VENV)])
        py = str(VENV / "Scripts" / "python.exe")
        run([py, "-m", "pip", "install", "--disable-pip-version-check",
             *[a for n in dev_venv.REQUIREMENTS for a in ("-r", n)]])
    except subprocess.CalledProcessError as e:
        print(f"[エラー] 導入に失敗しました（{e.cmd[0]} が終了コード {e.returncode}）", file=sys.stderr)
        return 1
    dev_venv.stamp_path(ROOT).write_text(json.dumps(dev_venv.current_digests(ROOT), indent=2), encoding="utf-8")
    print(".venv を作りました")
    return 0


if __name__ == "__main__":
    sys.exit(main())
