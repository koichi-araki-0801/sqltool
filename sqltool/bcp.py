"""bcp コマンドの組み立てと実行。"""
import os
import subprocess
import threading
from pathlib import Path

from sqltool.config import Server
from sqltool.names import ObjName


class BcpError(Exception):
    pass


class BcpNotFound(Exception):
    pass


class Cancelled(Exception):
    pass


def _trust(server: Server) -> list[str]:
    return ["-u"] if server.trust_server_certificate else []


def out_cmd(server: Server, obj: ObjName, file: Path) -> list[str]:
    return ["bcp", obj.three_part(), "out", str(file), "-n", "-T", "-S", server.server, *_trust(server)]


def in_cmd(server: Server, temp_table: str, file: Path) -> list[str]:
    return ["bcp", f"tempdb..{temp_table}", "in", str(file), "-n", "-E", "-T", "-S", server.server, *_trust(server)]


def run(cmd: list[str], cancel: threading.Event) -> None:
    """bcp を動かす。中止が立てば kill して Cancelled。終了コードが 0 でなければ BcpError。"""
    if cancel.is_set():
        raise Cancelled()
    try:
        # 窓の exe から動かすので、bcp のコンソールの窓を出さない
        flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **flags)
    except FileNotFoundError as e:
        raise BcpNotFound() from e
    chunks: list[bytes] = []
    reader = threading.Thread(target=lambda: chunks.append(p.stdout.read()), daemon=True)
    reader.start()
    try:
        while True:
            try:
                p.wait(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if cancel.is_set():
                    p.kill()
                    p.wait()
                    raise Cancelled() from None
    except BaseException:
        if p.poll() is None:
            p.kill()
            p.wait()
        raise
    finally:
        reader.join(timeout=5)
        p.stdout.close()
    if p.returncode != 0:
        text = b"".join(chunks).decode("oem", errors="replace")
        tail = "\n".join(text.strip().splitlines()[-20:])
        raise BcpError(tail or f"bcp が終了コード {p.returncode} で終わりました")
