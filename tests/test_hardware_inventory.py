import json
from pathlib import Path
import subprocess
import sys

import pytest

from holosim import hardware_inventory as hw


def test_windows_multiple_packages_and_zero_free(monkeypatch):
    def query(exe, *args):
        assert exe.name == "powershell.exe"
        assert "-NoProfile" in args and "-NonInteractive" in args
        assert args[-1] == hw._CIM
        return json.dumps({"cpu": [{"Name": "A", "NumberOfCores": 4},
                                   {"Name": "B", "NumberOfCores": 6}],
                           "total": 4096, "available": 0, "gpu": ["Integrated", "Discrete"]})

    monkeypatch.setattr(hw, "_query", query)
    data = hw._windows(Path("system"))
    assert data["physical_cores"] == 10
    assert data["cpu_models"] == ["A", "B"]
    assert data["display_adapters"] == ["Integrated", "Discrete"]
    assert data["ram"] == dict(total_bytes=4194304, available_bytes=0, available_percent=0)


def test_windows_partial_results(monkeypatch):
    monkeypatch.setattr(hw, "_query", lambda *_: '{"cpu":[{"NumberOfCores":8},{}],"total":42}')
    data = hw._windows(Path("system"))
    assert data["physical_cores"] is data["display_adapters"] is None
    assert data["ram"]["total_bytes"] == 42 * 1024
    assert data["ram"]["available_bytes"] is None


@pytest.mark.parametrize("response", ["", "not json", "[]"])
def test_cim_unavailable(monkeypatch, response):
    monkeypatch.setattr(hw, "_query", lambda *_: response)
    assert hw._windows(Path("system")) == {}


def test_linux_topology_and_available_ram(tmp_path):
    (tmp_path / "cpuinfo").write_text(
        "physical id: 0\ncore id: 0\n\nphysical id: 0\ncore id: 0\n\nphysical id: 1\ncore id: 0"
    )
    (tmp_path / "meminfo").write_text("MemTotal: 1024 kB\nMemFree: 10 kB\nMemAvailable: 256 kB")
    data = hw._linux(tmp_path)
    assert data["physical_cores"] == 2
    assert data["ram"]["available_percent"] == 25
    assert data["ram"]["available_bytes"] == 262144


def test_linux_missing_topology(tmp_path):
    (tmp_path / "cpuinfo").write_text("model name: Virtual CPU")
    assert hw._linux(tmp_path) == {"cpu_models": ["Virtual CPU"]}


def test_nvidia_memory_per_device(monkeypatch):
    monkeypatch.setattr(hw, "_query", lambda *_: "GPU A, 8192, 2048\nGPU B, N/A, N/A\n")
    first, second = hw._nvidia(Path("probe"))
    assert first["memory"] == dict(total_bytes=2**33, available_bytes=2**31, available_percent=25)
    assert second["name"] == "GPU B"
    assert all(v is None for v in second["memory"].values())


def test_invalid_values_are_unknown():
    assert hw._capacity(0, -1) == hw._capacity(None, None)
    assert hw._capacity(100, 101)["available_bytes"] is None
    assert hw._capacity(True, False)["available_percent"] is None


@pytest.mark.parametrize("error", [FileNotFoundError(), subprocess.TimeoutExpired("probe", 15)])
def test_missing_or_slow_command(monkeypatch, error):
    def fail(command, **kwargs):
        assert kwargs["shell"] is False and kwargs["timeout"] == 15
        raise error

    monkeypatch.setattr(subprocess, "run", fail)
    assert hw._nvidia(Path("probe")) is None


def test_unsupported_os_and_storage(monkeypatch):
    monkeypatch.setattr(hw, "_environment_identity", lambda: {
        "operating_system": "Other", "operating_system_release": "", "machine": ""})
    monkeypatch.setattr(hw.os, "cpu_count", lambda: None)

    def unavailable(_):
        raise OSError

    monkeypatch.setattr(hw.shutil, "disk_usage", unavailable)
    data = hw.inventory()
    assert data["logical_processors"] is data["architecture"] is data["nvidia_smi"] is None
    assert all(v is None for v in data["working_volume"].values())


def test_read_only_cli():
    run = subprocess.run([sys.executable, "-m", "holosim.hardware_inventory"],
                         check=True, capture_output=True, timeout=60)
    data = json.loads(run.stdout)
    assert data["type"] == "hardware_inventory"
    assert data["accepted"] is data["truth_claimed"] is False
    assert data["execution_authority"] == data["write_authority"] == "NONE"
    assert "UNKNOWN" in data["interpretation_notice"]
    assert "hostname" not in data and "serial" not in data
