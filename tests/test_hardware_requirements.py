"""Capacity comparisons concern declared budgets, never workload success."""

import hashlib
import json
import subprocess
import sys

import pytest

from holosim.hardware_inventory import _capacity
from holosim.hardware_requirements import calculate


MIB = 1048576


@pytest.fixture
def inventory():
    return dict(type="hardware_inventory", version=1, completed_utc="2026-12-12T00:00:00+00:00",
                physical_cores=6, logical_processors=12, ram=_capacity(16*MIB, 6*MIB),
                working_volume=_capacity(100*MIB, 0), nvidia_smi=None,
                display_adapters=["iGPU"], accepted=False, truth_claimed=False,
                write_authority="NONE", execution_authority="NONE")


def save(tmp_path, data):
    path = tmp_path / "report.json"
    path.write_bytes((json.dumps(data) + "\r\n").encode())
    return path


def test_budget_arithmetic(tmp_path, inventory):
    path = save(tmp_path, inventory)
    result = calculate(path, workers=4, physical_cores=7, logical_processors=8,
                       ram_mib=4, ram_per_worker_mib=1,
                       storage_mib=0, storage_per_worker_mib=2)
    assert result["topology"]["physical_cores"]["deficit"] == 1
    assert result["topology"]["logical_processors"]["headroom"] == 4
    assert result["ram"]["required"] == 8*MIB
    assert result["ram"]["available"] == dict(observed=6*MIB, status="DEFICIT",
                                              headroom=0, deficit=2*MIB)
    assert result["ram"]["total"]["headroom"] == 8*MIB
    assert result["working_volume"]["available"]["deficit"] == 8*MIB
    assert result["single_gpu"]["any_reported_device_available"] == "NOT_SPECIFIED"


def test_exact_fit_and_missing_readings(tmp_path, inventory):
    inventory.update(physical_cores=None, working_volume=_capacity(20*MIB, None))
    result = calculate(save(tmp_path, inventory), physical_cores=2, ram_mib=6,
                       storage_mib=10, gpu_mib=1)
    assert result["topology"]["physical_cores"]["status"] == "UNKNOWN"
    assert result["topology"]["logical_processors"]["status"] == "NOT_SPECIFIED"
    assert result["ram"]["available"] == dict(observed=6*MIB, status="MEETS", headroom=0, deficit=0)
    volume = result["working_volume"]
    assert volume["available"] == dict(observed=None, status="UNKNOWN", headroom=None, deficit=None)
    assert volume["total"]["status"] == "MEETS"
    assert result["single_gpu"]["any_reported_device_available"] == "UNKNOWN"


@pytest.mark.parametrize("free, expected", [
    ([], "UNKNOWN"), ([4, 4], "DEFICIT"), ([4, None], "UNKNOWN"),
    ([8, None], "MEETS"), ([0], "DEFICIT"), ([None, 9], "MEETS"),
])
def test_gpu_is_never_pooled(tmp_path, inventory, free, expected):
    inventory["nvidia_smi"] = [
        dict(name="same model", memory=_capacity(10*MIB, None if n is None else n*MIB))
        for n in free
    ]
    result = calculate(save(tmp_path, inventory), workers=2, gpu_mib=4, gpu_per_worker_mib=2)
    gpu = result["single_gpu"]
    assert gpu["required_bytes"] == 8*MIB
    assert gpu["any_reported_device_available"] == expected
    assert [row["index"] for row in gpu["reported_devices"]] == list(range(len(free)))
    assert all(row["total"]["headroom"] == 2*MIB for row in gpu["reported_devices"])


@pytest.mark.parametrize("args", [
    {}, dict(workers=2), dict(physical_cores=False), dict(logical_processors=0),
    dict(ram_mib=-1), dict(ram_mib=True), dict(gpu_mib=1.5), dict(storage_mib=0),
    dict(ram_mib=1, workers=0), dict(ram_mib=1, workers=True),
    dict(storage_mib=1, ram_per_worker_mib=1), dict(gpu_mib=1, gpu_per_worker_mib=-1),
    dict(workers=2**40, ram_mib=1, ram_per_worker_mib=2**30),
])
def test_invalid_workloads_rejected_before_read(tmp_path, args):
    with pytest.raises(ValueError):
        calculate(tmp_path / "absent", **args)


@pytest.mark.parametrize("field,value", [
    ("version", True), ("type", "other"), ("accepted", 0), ("truth_claimed", True),
    ("write_authority", "WRITE"), ("execution_authority", None),
    ("completed_utc", "2026-01-01"), ("physical_cores", False), ("logical_processors", -1),
    ("ram", _capacity(3, 1) | {"available_percent": 0}),
    ("ram", _capacity(3, 1) | {"available_bytes": 4}),
    ("ram", _capacity(3, 1) | {"total_bytes": True}),
    ("working_volume", _capacity(3, 0) | {"available_percent": False}),
    ("nvidia_smi", [{"name": "unknown"}]), ("nvidia_smi", [None]),
])
def test_invalid_inventory(tmp_path, inventory, field, value):
    inventory[field] = value
    with pytest.raises(ValueError):
        calculate(save(tmp_path, inventory), ram_mib=1)


def cli(path):
    return subprocess.run([sys.executable, "-m", "holosim.hardware_requirements",
                           path, "--ram-mib", "1"], capture_output=True, timeout=30)


def test_embedded_inventory_cli(tmp_path, inventory):
    report = dict(type="hardware_performance", version=1, inventory_before=inventory,
                  accepted=False, truth_claimed=False, write_authority="NONE",
                  execution_authority="NONE")
    path = save(tmp_path, report)
    raw = path.read_bytes()
    run = cli(path)
    assert run.returncode == 0
    data = json.loads(run.stdout)
    assert data["source"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert data["source"]["inventory_utc"] == inventory["completed_utc"]
    assert data["accepted"] is data["truth_claimed"] is False
    assert data["write_authority"] == data["execution_authority"] == "NONE"
    assert data["check"] == "DECLARED_CAPACITY_ONLY"
    assert path.read_bytes() == raw
    for obj in (report | {"accepted": True}, report | {"inventory_before": inventory | {"version": 2}}):
        with pytest.raises(ValueError):
            calculate(save(tmp_path, obj), ram_mib=1)


def test_invalid_files_no_partial_output(tmp_path, inventory):
    path = save(tmp_path, inventory)
    raw = path.read_bytes()
    path.write_bytes(b'{"version":1,' + raw[1:])
    run = cli(path)
    assert run.returncode == 1 and not run.stdout and b"duplicate" in run.stderr
    for bad in (b" " * 1048576 + raw, b"\xff", b"[" * 2000 + b"]" * 2000,
                b'{"other":NaN,' + raw[1:]):
        path.write_bytes(bad)
        with pytest.raises(ValueError):
            calculate(path, ram_mib=1)
