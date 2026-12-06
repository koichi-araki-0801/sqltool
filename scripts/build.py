"""SqlTool.exe を隔離 venv（.venv-build）で固める。

使い方（PowerShell から。Git Bash の PATH の OpenSSL を拾わないため）:
    uv run python scripts/build.py [--onedir] [--clean]
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv-build"
PY = VENV / "Scripts" / "python.exe"


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=ROOT, check=True, **kw)


def prepare_venv(clean: bool) -> None:
    if clean and VENV.exists():
        shutil.rmtree(VENV)
    if not PY.exists():
        run(["uv", "venv", str(VENV), "--python", "3.13"])
    run(["uv", "pip", "install", "--python", str(PY), "-r", "build-requirements.txt"])
    req = subprocess.run(["uv", "export", "--no-dev", "--no-hashes", "--frozen"], cwd=ROOT,
                         check=True, capture_output=True, text=True).stdout
    run(["uv", "pip", "install", "--python", str(PY), "-r", "-"], input=req, text=True)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--onedir", action="store_true")
    p.add_argument("--clean", action="store_true", help=".venv-build を作り直す")
    args = p.parse_args()
    prepare_venv(args.clean)
    env = dict(os.environ)
    env["ST_ONEDIR"] = "1" if args.onedir else "0"
    out = subprocess.run([str(PY), "-m", "PyInstaller", "--noconfirm", "--clean", "SqlTool.spec"],
                         cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    log = ROOT / "build" / ("onedir.log" if args.onedir else "onefile.log")
    log.parent.mkdir(exist_ok=True)
    log.write_text(out.stdout + out.stderr, encoding="utf-8")
    if out.returncode != 0:
        print((out.stdout + out.stderr)[-4000:])
        return out.returncode
    m = re.search(r"ST_COLLECTED_BYTES before=(\d+) after=(\d+)", out.stdout + out.stderr)
    if m:
        print(f"フックが集めた全体: {int(m[1]) / 1e6:.1f} MB → 残したもの: {int(m[2]) / 1e6:.1f} MB")
    if args.onedir:
        folder = ROOT / "dist" / "SqlTool"
        total = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
        exe = folder / "SqlTool.exe"
        print(f"{folder.relative_to(ROOT)}: {total / 1e6:.1f} MB（フォルダーの合計）")
    else:
        exe = ROOT / "dist" / "SqlTool.exe"
        print(f"{exe.relative_to(ROOT)}: {exe.stat().st_size / 1e6:.1f} MB")
    print(f"SHA-256 {exe.name}: {sha256(exe)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
