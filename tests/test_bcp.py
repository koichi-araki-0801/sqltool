import sys
import threading
from pathlib import Path

import pytest

from sqltool import transfer
from sqltool.model import Server, ObjName


def test_out_cmd():
    cmd = transfer.out_cmd(Server("srv"), ObjName("D", "dbo", "T"), Path("a.bcp"))
    assert cmd == ["bcp", "[D].[dbo].[T]", "out", "a.bcp", "-n", "-T", "-S", "srv"]


def test_in_cmd():
    cmd = transfer.in_cmd(Server("srv"), "##swap_x", Path("a.bcp"))
    assert cmd == ["bcp", "tempdb..##swap_x", "in", "a.bcp", "-n", "-E", "-T", "-S", "srv"]


def test_trust_adds_u():
    s = Server("srv", trust_server_certificate=True)
    assert transfer.out_cmd(s, ObjName("D", "dbo", "T"), Path("a"))[-1] == "-u"
    assert transfer.in_cmd(s, "##x", Path("a"))[-1] == "-u"


def test_run_error_has_tail():
    cmd = [sys.executable, "-c", "print('boom'); import sys; sys.exit(3)"]
    with pytest.raises(transfer.BcpError, match="boom"):
        transfer.run_bcp(cmd, threading.Event())


def test_run_ok():
    transfer.run_bcp([sys.executable, "-c", "pass"], threading.Event())


def test_run_cancel_kills():
    ev = threading.Event()
    threading.Timer(0.5, ev.set).start()
    with pytest.raises(transfer.Cancelled):
        transfer.run_bcp([sys.executable, "-c", "import time; time.sleep(30)"], ev)


def test_run_hides_console_window(monkeypatch):
    seen = {}

    class FakePopen:
        def __init__(self, cmd, **kw):
            seen.update(kw)
            raise FileNotFoundError()

    monkeypatch.setattr(transfer.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(transfer.os, "name", "nt")
    with pytest.raises(transfer.BcpNotFound):
        transfer.run_bcp(["bcp"], threading.Event())
    assert seen.get("creationflags") == transfer.subprocess.CREATE_NO_WINDOW
