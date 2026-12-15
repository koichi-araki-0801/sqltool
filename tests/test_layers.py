"""Qt に依存しないモジュールが PySide6 を読まないこと（統合先で Qt なしに使えるように）。

pytest-qt が先に PySide6 を読むので、同じプロセスでは確かめられない。子プロセスで読む。
"""
import subprocess
import sys
from pathlib import Path

CORE = ("model", "catalog", "apply", "transfer", "jobs")


def test_core_modules_do_not_import_qt():
    code = (
        "import sys\n"
        + "".join(f"import sqltool.{m}\n" for m in CORE)
        + "print(sorted(m for m in sys.modules if m.split('.')[0] == 'PySide6'))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                         cwd=Path(__file__).resolve().parent.parent)
    assert out.stdout.strip() == "[]"
