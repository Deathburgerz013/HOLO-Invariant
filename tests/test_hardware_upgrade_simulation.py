"""Hypothetical totals must remain separate from saved evidence."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from holosim.hardware_capacity_planning import plan
from holosim.hardware_inventory import _capacity
from holosim.hardware_upgrade_simulation import simulate

MIB = 1024**2
FLAGS = dict(accepted=False, truth_claimed=False, write_authority="NONE",
             execution_authority="NONE")
BUDGET = dict(physical_cores=1, logical_processors=2, workers=2, ram_mib=2,
              ram_per_worker_mib=1, storage_mib=10, gpu_mib=2)


@pytest.fixture
def files(tmp_path):
    def write(gpus=(8,), ram=40, budget=BUDGET, embedded=False):
        inv = dict(type="hardware_inventory", version=1, **FLAGS,
                   completed_utc="2026-01-01T00:00:00+00:00",
                   physical_cores=6, logical_processors=12,
                   ram=_capacity(None if ram is None else ram*MIB, 0),
                   working_volume=_capacity(100*MIB, 0),
                   nvidia_smi=[dict(name="GPU", memory=_capacity(
                       None if n is None else n*MIB, None)) for n in gpus] or None)
        if embedded:
            inv = dict(type="hardware_performance", version=1, inventory_before=inv, **FLAGS)
        profile = dict(type="hardware_workload_profile", version=1, budget=budget, **FLAGS)
        paths = tmp_path / "saved inventory.json", tmp_path / "profile.json"
        for path, data in zip(paths, (inv, profile)):
            path.write_bytes(json.dumps(data).encode() + b" \r\n")
        return paths
    return write


@pytest.mark.parametrize("changes,count,limits", [
    (dict(gpu_mib=16), 6, ["physical_cores", "logical_processors"]),
    (dict(ram_mib=80), 4, ["single_gpu"]),
    (dict(storage_mib=9), 0, ["working_volume"]),
    (dict(gpu_mib=10, ram_mib=20, storage_mib=50), 5, ["ram", "working_volume", "single_gpu"]),
    (dict(gpu_mib=3), 1, ["single_gpu"]),
])
def test_absolute_totals(files, changes, count, limits):
    paths = files(gpus=(8, 8))
    result = simulate(*paths, **changes)
    actual = plan(paths[0], **BUDGET)
    assert actual["available"]["max_instances"] == 0
    assert result["saved_totals"]["gpu_device_bytes"] == [8*MIB, 8*MIB]
    assert result["baseline_total"]["max_instances"] == 4
    for key, value in result["baseline_total"].items():
        assert value == actual["total"][key]
    assert result["hypothetical_total"]["max_instances"] == count
    assert result["hypothetical_total"]["known_limiting_resources"] == limits
    assert result["instance_delta"] == count - 4
    assert result["per_instance"] == actual["per_instance"]


@pytest.mark.parametrize("gpus,ram,change,before,after", [
    ((), 40, dict(gpu_mib=8), None, 4),
    ((8, None), 40, dict(ram_mib=80), None, None),
    ((12, None), 40, dict(ram_mib=20), 6, 5),
    ((8,), None, dict(storage_mib=1), None, 0),
    ((8,), None, dict(ram_mib=12), None, 3),
])
def test_unknowns(files, gpus, ram, change, before, after):
    result = simulate(*files(gpus, ram), **change)
    assert result["baseline_total"]["max_instances"] == before
    assert result["hypothetical_total"]["max_instances"] == after
    assert result["instance_delta"] == (None if None in (before, after) else after-before)


@pytest.mark.parametrize("change", [{}, dict(ram_mib=True), dict(gpu_mib=0),
                                    dict(storage_mib=-1), dict(ram_mib=2**43),
                                    dict(gpu_mib=1.0)])
def test_invalid_amounts(change):
    with pytest.raises(ValueError):
        simulate("missing", "missing", **change)


def test_capture_once(files, monkeypatch):
    paths = files()
    original = Path.open
    calls = []

    def track(self, *args, **kwargs):
        calls.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", track)
    simulate(*paths, gpu_mib=16)
    assert sorted(calls) == sorted(paths)


def cli(path, profile, *args):
    return subprocess.run([sys.executable, "-m", "holosim.hardware_upgrade_simulation",
                           path, "--profile", profile, *args], capture_output=True, timeout=30)


def test_embedded_cli(files):
    paths = files(embedded=True)
    raw = [p.read_bytes() for p in paths]
    proc = cli(*paths, "--new-gpu-mib", "16")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data == simulate(*paths, gpu_mib=16)
    assert data["replacement_bytes"] == {"single_gpu": 16*MIB}
    assert data["check"] == "HYPOTHETICAL_TOTAL_CAPACITY_ONLY"
    for key, value in FLAGS.items():
        assert data[key] == value and type(data[key]) is type(value)
    for key, content in zip(("source", "profile_source"), raw):
        assert data[key]["sha256"] == hashlib.sha256(content).hexdigest()
    assert [p.read_bytes() for p in paths] == raw


@pytest.mark.parametrize("case", ["profile", "source", "repeat", "omitted", "no-change"])
def test_fail_closed(files, case):
    paths = files(budget={"ram_mib": 1} if case == "omitted" else BUDGET)
    args = ["--new-gpu-mib", "8"]
    if case in ("profile", "source"):
        path = paths[int(case == "profile")]
        path.write_bytes(path.read_bytes().replace(b"false", b"true"))
    elif case == "repeat":
        args *= 2
    elif case == "no-change":
        args.clear()
    proc = cli(*paths, *args)
    assert proc.returncode == 1 and not proc.stdout and b"Traceback" not in proc.stderr
