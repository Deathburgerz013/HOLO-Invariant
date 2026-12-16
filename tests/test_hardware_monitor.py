"""Sample math and platform boundaries without real device dependencies."""

import ctypes
from io import BytesIO
from pathlib import Path

import pytest

from holosim import hardware_monitor as mon


@pytest.mark.parametrize("last,expected", [
    ((200, 60), 75), ((200, 135), 0), ((200, 35), 100),
    ((100, 35), None), ((200, 34), None), ((200, 136), None), (None, None),
])
def test_delta(monkeypatch, last, expected):
    ticks = iter([(100, 35), last])
    monkeypatch.setattr(mon.time, "sleep", lambda _: None)
    assert mon._cpu(lambda: next(ticks)) == expected


def test_linux(monkeypatch):
    monkeypatch.setattr(Path, "open", lambda *args: BytesIO(b"cpu 10 2 3 4 5 6 7 8 9 10\n"))
    assert mon._linux_ticks() == (45, 9)


def test_windows():
    class Kernel:
        def GlobalMemoryStatusEx(self, pointer):
            info = pointer._obj
            assert info.length == ctypes.sizeof(mon._Memory) == 64
            info.total, info.available = 2**35, 0
            return 1

        def GetSystemTimes(self, idle, kernel, user):
            idle._obj.value, kernel._obj.value, user._obj.value = 15, 40, 2**40
            return 1

    assert mon._windows_ticks(Kernel()) == (2**40 + 40, 15)
    assert mon._windows_memory(Kernel()) == mon._capacity(2**35, 0)


@pytest.mark.parametrize("text,load,total,free", [
    ("0, 8192, 7000\r\n", 0, 8192, 7000), ("N/A, 1, 0", None, 1, 0),
    ("101, 1, 2", None, 1, None), ("100, N/A, N/A", 100, None, None),
    ("", None, None, None), ("5,1,0\n6,2,1", None, None, None),
])
def test_device_zero(monkeypatch, text, load, total, free):
    def query(path, *args):
        assert "--id=0" in args
        return text
    monkeypatch.setattr(mon, "_query", query)
    assert mon._gpu(Path("test")) == (load, mon._capacity(total, free, 1024**2))


def test_unsupported(monkeypatch):
    monkeypatch.setattr(mon.platform, "system", lambda: "Other")

    def missing(path):
        raise OSError

    monkeypatch.setattr(mon.shutil, "disk_usage", missing)
    data = mon.sample()
    assert data["cpu_percent"] is data["gpu_percent"] is None
    assert data["working_volume"]["available_bytes"] is None
    assert data["completed_utc"].endswith("+00:00")
    assert data["accepted"] is data["truth_claimed"] is False
    assert data["execution_authority"] == data["write_authority"] == "NONE"
