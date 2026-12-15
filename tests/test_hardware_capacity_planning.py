"""Capacity arithmetic is not a benchmark or an allocation."""

import hashlib
import json
import subprocess
import sys

import pytest

from holosim.hardware_capacity_planning import plan
from holosim.hardware_inventory import _capacity


MIB = 1048576


@pytest.fixture
def report(tmp_path):
    def write(devices=(), **updates):
        data = dict(type="hardware_inventory", version=1, completed_utc="2026-01-01T00:00:00+00:00",
                    physical_cores=6, logical_processors=12, ram=_capacity(16*MIB, 7*MIB),
                    working_volume=_capacity(90*MIB, 40*MIB),
                    nvidia_smi=[dict(name="GPU", memory=_capacity(10*MIB, n))
                                for n in devices] or None,
                    accepted=False, truth_claimed=False, write_authority="NONE",
                    execution_authority="NONE")
        data.update(updates)
        path = tmp_path / "inventory.json"
        path.write_bytes(json.dumps(data).encode())
        return path
    return write


def test_tied_limits_and_remaining_after_joint_count(report):
    data = plan(report(), workers=2, physical_cores=2, logical_processors=3,
                ram_mib=0, ram_per_worker_mib=1, storage_mib=10)
    free, total = data["available"], data["total"]
    assert free["max_instances"] == 3
    assert free["known_limiting_resources"] == ["physical_cores", "ram"]
    assert free["resources"]["ram"]["remaining"] == MIB
    assert free["resources"]["working_volume"]["remaining"] == 10*MIB
    assert free["resources"]["logical_processors"]["remaining"] == 3
    assert total["known_limiting_resources"] == ["physical_cores"]
    assert total["resources"]["ram"]["remaining"] == 10*MIB
    assert free["single_gpu"]["status"] == "NOT_SPECIFIED"


def test_fixed_budget_is_charged_per_copy(report):
    result = plan(report(), workers=2, ram_mib=2, ram_per_worker_mib=1)
    assert result["available"]["max_instances"] == 1
    assert result["total"]["max_instances"] == 4
    assert result["total"]["resources"]["ram"]["remaining"] == 0


@pytest.mark.parametrize("n", [0, MIB-1, MIB, 3*MIB-1, 2**63-1])
def test_integer_boundaries(report, n):
    result = plan(report(ram=_capacity(2**63-1, n)), ram_mib=1)["available"]
    assert result["max_instances"] == n // MIB
    assert result["resources"]["ram"]["remaining"] == n % MIB


def test_no_pooling_or_negative_remainder(report):
    result = plan(report([3*MIB, 5*MIB]), gpu_mib=2)["available"]
    assert result["max_instances"] == 2
    assert result["known_limiting_resources"] == ["single_gpu"]
    a, b = result["single_gpu"]["devices"]
    assert a["remaining"] is None and b["remaining"] == MIB
    assert a["index"] != b["index"]


@pytest.mark.parametrize("devices, expected", [
    ([], None), ([None], None), ([MIB, None], None), ([3*MIB, None], 3),
    ([None, 4*MIB], 3), ([0, None], None), ([0, 0], 0), ([MIB, 2*MIB], 2),
])
def test_alternative_devices(report, devices, expected):
    result = plan(report(devices), physical_cores=2, gpu_mib=1)["available"]
    assert result["max_instances"] == expected
    if expected is None:
        assert result["status"] == "UNKNOWN"
        assert result["known_upper_bound"] == 3
        assert result["known_limiting_resources"] == []
        assert result["resources"]["physical_cores"]["remaining"] is None


def test_missing_only_constraint(report):
    result = plan(report(), gpu_mib=1)["available"]
    assert result["unknown_resources"] == ["single_gpu"]
    assert result["known_upper_bound"] is result["max_instances"] is None


def test_unknown_host_and_decisive_zero(report):
    data = plan(report(physical_cores=None, ram=_capacity(5*MIB, 0)), physical_cores=1, ram_mib=1)
    assert data["available"]["max_instances"] == 0
    assert data["available"]["unknown_resources"] == ["physical_cores"]
    assert data["total"]["max_instances"] is None
    assert data["total"]["known_upper_bound"] == 5


def test_cli_contract(report):
    path = report()
    raw = path.read_bytes()
    command = [sys.executable, "-m", "holosim.hardware_capacity_planning", path, "--ram-mib", "2"]
    result = subprocess.run(command, capture_output=True, timeout=30, check=True)
    data = json.loads(result.stdout)
    assert data == plan(path, ram_mib=2)
    assert data["source"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert path.read_bytes() == raw
    assert data["truth_claimed"] is data["accepted"] is False
    assert data["write_authority"] == data["execution_authority"] == "NONE"
    report(accepted=0)
    bad = subprocess.run(command, capture_output=True, timeout=30)
    assert bad.returncode == 1 and not bad.stdout
    with pytest.raises(ValueError):
        plan(report(), workers=0, ram_mib=1)
