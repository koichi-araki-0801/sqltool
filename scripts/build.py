"""SqlTool を隔離 venv（.venv-build）で onedir に固める（dist\\SqlTool\\SqlTool.exe と _internal\\）。

基になる Python（setup_dev.find_base_python。py -3.13 か PATH の python）から .venv-build を作り、
requirements.txt を pip で入れ、packaging\\sqltool.spec で PyInstaller を呼ぶ。ビルドの後で
できた exe の --smoke（窓を出さずに画面を読む）を流し、失敗ならビルドを失敗にする。
標準ライブラリだけを使う。

使い方（scripts\\build.bat から呼ぶのが通常の入口）:
    .venv\\Scripts\\python.exe scripts\\build.py [clean] [--no-pause]
    clean       .venv-build・build\\・dist\\SqlTool\\ を作り直す
    --no-pause  最後に止まらない
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dev_venv  # noqa: E402
import setup_dev  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv-build"
PY = VENV / "Scripts" / "python.exe"
DIST = ROOT / "dist" / "SqlTool"
WORK = ROOT / "build"
STAMP_NAME = "sqltool-build.json"  # .venv-build の中に置く。requirements.txt のダイジェスト


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="SqlTool を onedir に固める")
    p.add_argument("clean", nargs="?", choices=["clean"], help=".venv-build・build・dist\\SqlTool を作り直す")
    p.add_argument("--no-pause", action="store_true", help="最後に止まらない")
    args = p.parse_args(argv)
    args.clean = args.clean == "clean"
    return args


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)


def _build_stamp() -> Path:
    return VENV / STAMP_NAME


def _requirements_digest() -> str:
    return dev_venv.file_digest(ROOT / "requirements.txt")


def _venv_is_fresh() -> bool:
    try:
        stamp = json.loads(_build_stamp().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return PY.exists() and isinstance(stamp, dict) and stamp.get("requirements.txt") == _requirements_digest()


def prepare_venv(clean: bool) -> None:
    """.venv-build を用意する。記録が今の requirements.txt と一致すれば何もしない。

    一致しなければ消して作り直す（上書きで入れ直すと、requirements から消した依存が残るため）。
    記録は導入がすべて通ってから書く。
    """
    if clean:
        for path in (VENV, WORK, DIST):
            if path.exists():
                shutil.rmtree(path)
    if _venv_is_fresh():
        print(".venv-build は最新です（導入を省きます）")
        return
    _build_stamp().unlink(missing_ok=True)
    if VENV.exists():
        shutil.rmtree(VENV)
    base = setup_dev.find_base_python()
    setup_dev.require_313(base)
    run([*base, "-m", "venv", str(VENV)])
    run([str(PY), "-m", "pip", "install", "--disable-pip-version-check", "-r", "requirements.txt"])
    _build_stamp().write_text(json.dumps({"requirements.txt": _requirements_digest()}, indent=2), encoding="utf-8")


def pyinstaller() -> int:
    out = subprocess.run([str(PY), "-m", "PyInstaller", str(ROOT / "packaging" / "sqltool.spec"),
                          "--noconfirm", "--clean", "--distpath", str(ROOT / "dist"), "--workpath", str(WORK)],
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    WORK.mkdir(exist_ok=True)
    (WORK / "build.log").write_text(out.stdout + out.stderr, encoding="utf-8")
    if out.returncode != 0:
        print((out.stdout + out.stderr)[-4000:])
        print(f"[エラー] PyInstaller が失敗しました（全文は {WORK / 'build.log'}）")
        return out.returncode
    m = re.search(r"ST_COLLECTED_BYTES before=(\d+) after=(\d+)", out.stdout + out.stderr)
    if m:
        print(f"フックが集めた全体: {int(m[1]) / 1e6:.1f} MB → 残したもの: {int(m[2]) / 1e6:.1f} MB")
    return 0


def smoke() -> int:
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
    try:
        # 固めた exe は環境変数の PYTHONIOENCODING を見ないので、Windows の ANSI コードページ（mbcs）で受け取る
        out = subprocess.run([str(DIST / "SqlTool.exe"), "--smoke"], cwd=DIST, env=env, capture_output=True,
                             text=True, encoding="mbcs", errors="replace", timeout=120)
    finally:
        # 起動の確かめで exe の隣にできたログは配らないので消す
        shutil.rmtree(DIST / "logs", ignore_errors=True)
    print((out.stdout + out.stderr).strip())
    if out.returncode != 0:
        print("[エラー] できた exe の起動の確かめ（--smoke）が失敗しました")
    return out.returncode


def build(args: argparse.Namespace) -> int:
    try:
        prepare_venv(args.clean)
    except subprocess.CalledProcessError as e:
        print(f"[エラー] .venv-build の用意に失敗しました（終了コード {e.returncode}）")
        return 1
    rc = pyinstaller() or smoke()
    if rc == 0:
        total = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file())
        print(f"{DIST.relative_to(ROOT)}: {total / 1e6:.1f} MB（フォルダーの合計）")
    return rc


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    rc = 1
    try:
        rc = build(args)
    except (Exception, SystemExit) as e:  # require_313 は SystemExit で止まる
        print(f"[エラー] ビルドが止まりました：{e}")
    finally:
        # ダブルクリックで流したときに、成否を読む前に窓が閉じないようにする
        if not args.no_pause:
            input("Enter で閉じます…")
    return rc


if __name__ == "__main__":
    sys.exit(main())
