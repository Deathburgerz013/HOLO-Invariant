"""Target minimums and the forward planner agree at whole-instance boundaries."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from holosim.hardware_capacity_planning import plan
from holosim.hardware_inventory import _capacity
from holosim.hardware_target_requirements import calculate_target

MIB = 1024**2
FLAGS = dict(accepted=False, truth_claimed=False, execution_authority="NONE", write_authority="NONE")
BUDGET = dict(workers=2, physical_cores=1, logical_processors=2, ram_mib=2,
              ram_per_worker_mib=1, storage_mib=10, gpu_mib=0, gpu_per_worker_mib=1)


@pytest.fixture
def files(tmp_path):
    def write(budget=BUDGET, devices=(8, 8), embedded=False):
        profile = dict(type="hardware_workload_profile", version=1, budget=budget, **FLAGS)
        inv = dict(type="hardware_inventory", version=1, completed_utc="2026-01-01T00:00:00+00:00",
                   physical_cores=6, logical_processors=12, ram=_capacity(40*MIB, 12*MIB-1),
                   working_volume=_capacity(100*MIB, 40*MIB),
                   nvidia_smi=[dict(name="card", memory=_capacity(n*MIB, n*MIB)
                                    if n is not None else _capacity(None, None))
                               for n in devices] or None, **FLAGS)
        if embedded:
            inv = dict(type="hardware_performance", version=1, inventory_before=inv, **FLAGS)
        paths = tmp_path / "profile file.json", tmp_path / "report.json"
        for path, obj in zip(paths, (profile, inv)):
            path.write_bytes(json.dumps(obj).encode() + b" \r\n")
        return paths
    return write


def test_profile_only(files):
    p, source = files()
    source.unlink()
    result = calculate_target(p, 8)
    assert result["required"] == dict(physical_cores=8, logical_processors=16,
                                      ram_bytes=32*MIB, working_volume_bytes=80*MIB,
                                      single_gpu_bytes=16*MIB)
    assert result["source"] is result["available"] is result["total"] is None


@pytest.mark.parametrize("count", [1, 2, 3, 4, 5, 8])
def test_forward_inverse(files, count):
    p, source = files()
    forward = plan(source, **BUDGET)
    result = calculate_target(p, count, source)
    for basis in ("available", "total"):
        expected = "MEETS" if count <= forward[basis]["max_instances"] else "DEFICIT"
        assert result[basis]["status"] == expected
    ram = result["available"]["resources"]["ram"]
    assert ram["deficit"] == max(0, (4*count-12)*MIB+1)
    assert ram["headroom"] == max(0, (12-4*count)*MIB-1)


def test_simultaneous_deficits_and_no_pooling(files):
    p, source = files()
    result = calculate_target(p, 8, source)
    assert result["total"]["deficit_resources"] == [
        "physical_cores", "logical_processors", "single_gpu"]
    assert result["available"]["deficit_resources"] == [
        "physical_cores", "logical_processors", "ram", "working_volume", "single_gpu"]
    rows = result["total"]["resources"]["single_gpu"]["devices"]
    assert [row["deficit"] for row in rows] == [8*MIB, 8*MIB]


@pytest.mark.parametrize("devices,status", [
    ((), "UNKNOWN"), ((None, 3), "UNKNOWN"), ((None, 4), "MEETS"),
    ((3, 3), "DEFICIT"), ((4,), "MEETS"),
])
def test_device_alternatives(files, devices, status):
    p, source = files({"gpu_mib": 2}, devices)
    result = calculate_target(p, 2, source)
    assert result["required"]["ram_bytes"] is None
    for basis in ("available", "total"):
        assert result[basis]["status"] == status
        assert result[basis]["resources"]["physical_cores"]["status"] == "NOT_SPECIFIED"


def test_unknown_does_not_hide_deficit_or_zero_free(files):
    p, source = files(devices=())
    obj = json.loads(source.read_bytes())
    obj["ram"] = _capacity(40*MIB, 0)
    source.write_bytes(json.dumps(obj).encode())
    result = calculate_target(p, 1, source)
    assert result["available"]["unknown_resources"] == ["single_gpu"]
    assert result["available"]["status"] == "DEFICIT"
    assert result["available"]["resources"]["ram"]["deficit"] == 4*MIB
    assert result["total"]["status"] == "UNKNOWN"


@pytest.mark.parametrize("n", [True, 0, -1, 1.0, "2", None, 2**63])
def test_bad_count_before_read(n):
    with pytest.raises(ValueError):
        calculate_target("absent", n)


def test_signed_boundaries(files):
    p, _ = files({"physical_cores": 1})
    assert calculate_target(p, 2**63-1)["required"]["physical_cores"] == 2**63-1
    for budget, n in (({"physical_cores": 2}, 2**62), ({"ram_mib": 1}, 2**43)):
        p, _ = files(budget)
        with pytest.raises(ValueError):
            calculate_target(p, n, "absent")


def test_reads_once(files, monkeypatch):
    p, source = files()
    calls = []
    original = Path.open

    def track(self, *args, **kwargs):
        calls.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", track)
    calculate_target(p, 3, source)
    assert calls == [p, source]


def cli(p, *args):
    return subprocess.run([sys.executable, "-m", "holosim.hardware_target_requirements",
                           "--profile", p, "--instances", "8", *args],
                          capture_output=True, timeout=30)


@pytest.mark.parametrize("embedded", [False, True])
def test_cli_identity(files, embedded):
    p, source = files(embedded=True)
    paths = [source] if embedded else []
    raw = [f.read_bytes() for f in [p, *paths]]
    proc = cli(p, *paths)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result == calculate_target(p, 8, *paths)
    for key, val in FLAGS.items():
        assert result[key] == val and type(result[key]) is type(val)
    for key, content in zip(("profile_source", "source"), raw):
        assert result[key]["sha256"] == hashlib.sha256(content).hexdigest()
    assert raw == [f.read_bytes() for f in [p, *paths]]


@pytest.mark.parametrize("case", ["profile", "inventory", "duplicate", "count", "repeat"])
def test_fail_closed(files, case):
    p, source = files()
    extra = []
    if case in ("profile", "inventory"):
        path = p if case == "profile" else source
        path.write_bytes(path.read_bytes().replace(b"false", b"true"))
    elif case == "duplicate":
        p.write_bytes(b'{"version":1,' + p.read_bytes()[1:])
    else:
        extra = ["--instances", "1"] if case == "count" else ["--profile", p]
    proc = cli(p, source, *extra)
    assert proc.returncode == 1 and not proc.stdout and b"Traceback" not in proc.stderr
