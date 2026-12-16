"""Mixed costs preserve profile identity, omissions and one-device placement."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from holosim.hardware_inventory import _capacity
from holosim.hardware_mixed_workloads import calculate_mixed
from holosim.hardware_target_requirements import calculate_target

MIB = 1024**2
FLAGS = dict(accepted=False, truth_claimed=False, execution_authority="NONE", write_authority="NONE")


def save(path, kind, **values):
    obj = dict(type=kind, version=1, **FLAGS, **values)
    path.write_bytes(json.dumps(obj).encode() + b" \r\n")
    return path


@pytest.fixture
def files(tmp_path):
    a = save(tmp_path / "first profile.json", "hardware_workload_profile",
             budget=dict(workers=2, ram_mib=1, ram_per_worker_mib=2, physical_cores=1, gpu_mib=2))
    b = save(tmp_path / "b.json", "hardware_workload_profile",
             budget=dict(storage_mib=8, logical_processors=4, ram_mib=2, gpu_mib=4))
    inv = save(tmp_path / "inventory.json", "hardware_inventory",
               completed_utc="2026-01-01T00:00:00+00:00", physical_cores=6, logical_processors=12,
               ram=_capacity(12*MIB, 12*MIB-1), working_volume=_capacity(20*MIB, 0),
               nvidia_smi=[dict(name="card", memory=_capacity(8*MIB, 4*MIB))]*2)
    return a, b, inv


def test_additive_margins(files):
    a, b, inv = files
    result = calculate_mixed([(a, 2), (b, 1)], inv)
    assert result["total_instances"] == 3
    assert result["required"] == dict(physical_cores=2, logical_processors=4, ram_bytes=12*MIB,
                                      working_volume_bytes=8*MIB, single_gpu_bytes=8*MIB)
    for i, (profile, n) in enumerate([(a, 2), (b, 1)]):
        row = result["workloads"][i]
        assert row["index"] == i and row["instances"] == n
        single = calculate_target(profile, n)
        for key in ("required", "per_instance", "profile_source"):
            assert row[key] == single[key]
    free, total = result["available"], result["total"]
    assert free["deficit_resources"] == ["ram", "working_volume", "single_gpu"]
    assert free["resources"]["ram"]["deficit"] == 1
    assert free["resources"]["working_volume"]["deficit"] == 8*MIB
    assert [d["deficit"] for d in free["resources"]["single_gpu"]["devices"]] == [4*MIB]*2
    assert total["status"] == "MEETS"
    assert total["resources"]["ram"]["headroom"] == 0
    assert total["resources"]["working_volume"]["headroom"] == 12*MIB


def test_order_only_changes_contributions(files):
    a, b, inv = files
    left = calculate_mixed([(a, 2), (b, 1)], inv)
    right = calculate_mixed([(b, 1), (a, 2)], inv)
    for key in ("required", "available", "total"):
        assert left[key] == right[key]
    assert left["workloads"][0]["profile_source"] == right["workloads"][1]["profile_source"]


def test_repeated_path_once(files, monkeypatch):
    a, b, inv = files
    expected = calculate_target(a, 3, inv)
    calls = []
    original = Path.open

    def track(self, *args, **kwargs):
        calls.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", track)
    result = calculate_mixed([(a, 1), (str(a), 2)], inv)
    assert calls == [a, inv]
    assert len(result["workloads"]) == 2
    for key in ("required", "available", "total"):
        assert result[key] == expected[key]
    assert result["required"]["working_volume_bytes"] is None


@pytest.mark.parametrize("devices,status", [
    ([], "UNKNOWN"), ([4, None], "UNKNOWN"), ([8, None], "MEETS"), ([4, 4], "DEFICIT"),
])
def test_gpu_and_host_unknowns(files, devices, status):
    a, b, inv = files
    obj = json.loads(inv.read_bytes())
    obj["nvidia_smi"] = [dict(name="card", memory=_capacity(n*MIB if n else None, None))
                         for n in devices]
    inv.write_bytes(json.dumps(obj).encode())
    result = calculate_mixed([(a, 2), (b, 1)], inv)
    assert result["total"]["status"] == status
    assert result["available"]["status"] == "DEFICIT"
    assert result["available"]["unknown_resources"] == ["single_gpu"]


@pytest.mark.parametrize("bad", [[], [("x", 1)]*65, [("x",)], [(None, 1)], [("x", True)],
                                 [("x", 0)], [("x", -1)], [("x", 1.5)], [("x", 2**63)],
                                 [("x", 2**63-1), ("y", 1)]])
def test_invalid_entries(bad):
    with pytest.raises(ValueError):
        calculate_mixed(bad)


def test_boundaries(files):
    a, b, inv = files
    save(a, "hardware_workload_profile", budget={"physical_cores": 1})
    assert calculate_mixed([(a, 2**63-1)])["required"]["physical_cores"] == 2**63-1
    assert calculate_mixed([(a, 1)]*64)["total_instances"] == 64
    save(b, "hardware_workload_profile", budget={"ram_mib": 1})
    for items in ([(b, 2**43)], [(b, 2**43-1), (b, 1)]):
        with pytest.raises(ValueError):
            calculate_mixed(items, "missing-inventory")


def cli(*args):
    return subprocess.run([sys.executable, "-m", "holosim.hardware_mixed_workloads", *args],
                          capture_output=True, timeout=30)


@pytest.mark.parametrize("embedded", [False, True])
def test_cli(files, embedded):
    a, b, inv = files
    if embedded:
        save(inv, "hardware_performance", inventory_before=json.loads(inv.read_bytes()))
    raw = [p.read_bytes() for p in files]
    proc = cli(*([inv] if embedded else []), "--workload", a, "2", "--workload", b, "1")
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result == calculate_mixed([(a, 2), (b, 1)], inv if embedded else None)
    if embedded:
        assert result["source"]["sha256"] == hashlib.sha256(raw[2]).hexdigest()
    else:
        assert result["source"] is result["total"] is result["available"] is None
    for row, content in zip(result["workloads"], raw):
        assert row["profile_source"]["sha256"] == hashlib.sha256(content).hexdigest()
    for key, value in FLAGS.items():
        assert result[key] == value and type(result[key]) is type(value)
    assert raw == [p.read_bytes() for p in files]


@pytest.mark.parametrize("case", ["second", "source", "duplicate", "zero", "text"])
def test_no_partial_output(files, case):
    a, b, inv = files
    if case in ("second", "source"):
        path = b if case == "second" else inv
        path.write_bytes(path.read_bytes().replace(b"false", b"true"))
    if case == "duplicate":
        b.write_bytes(b'{"version":1,' + b.read_bytes()[1:])
    count = {"zero": "0", "text": "two"}.get(case, "1")
    proc = cli(inv, "--workload", a, "1", "--workload", b, count)
    assert proc.returncode == 1 and not proc.stdout and b"Traceback" not in proc.stderr
