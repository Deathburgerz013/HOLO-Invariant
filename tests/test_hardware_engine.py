"""Check report composition independently of real benchmark timing."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from holosim import hardware_engine as engine
from holosim import hardware_performance as perf
from holosim import hardware_workload_comparison as comparator
from holosim.hardware_capacity_planning import plan
from holosim.hardware_inventory import _capacity
from holosim.hardware_requirements import calculate

MIB = 1024**2
BUDGET = dict(workers=3, ram_mib=1, ram_per_worker_mib=1, gpu_mib=1)


@pytest.fixture
def inputs(tmp_path):
    paths = []
    for size in (2, 4):
        stamp = f"2026-01-01T00:00:0{size}+00:00"
        env = perf._environment_identity()
        inventory = dict(
            type="hardware_inventory", version=1, completed_utc=stamp,
            os=env["operating_system"], architecture=env["machine"],
            release=env["operating_system_release"], cpu_models=["test"],
            physical_cores=6, logical_processors=12, ram=_capacity(16*MIB, size*2*MIB),
            working_volume=_capacity(100*MIB, None),
            nvidia_smi=None if size == 4 else [
                dict(name="test", memory=_capacity(8*MIB, 5*MIB), unrelated="private")],
            unrelated="private", **comparator._DENIED,
        )
        workloads = perf._workload_specs()
        for name, row in workloads.items():
            row["reference_results"] = comparator._REFERENCE[name]
            row["speedup"] = float(size)
            for n in (1, size):
                samples = [dict(elapsed_ns=100 // n, participating_processes=n) for _ in range(3)]
                row["runs"][str(n)] = perf._summary(row["units_per_batch"], samples)
        report = dict(type="hardware_performance", version=1, environment=env,
                      completed_utc=stamp, conditions=perf._conditions(size, 3),
                      workloads=workloads, inventory_before=inventory,
                      interpretation_notice=perf._NOTICE, **comparator._DENIED)
        path = tmp_path / f"report {size}.json"
        path.write_bytes((json.dumps(report) + "\r\n").encode())
        paths.append(path)
    return paths


def test_preserves_component_results_and_source_identity(inputs):
    data = engine.build_report(*reversed(inputs), **BUDGET)
    assert data == engine.build_report(*inputs, **BUDGET)
    assert data["comparison"] == comparator.compare(*inputs)
    assert "private" not in json.dumps(data)
    for key, path in zip(("2", "4"), inputs):
        row = data["observations"][key]
        raw = path.read_bytes()
        assert row["measurements"] == json.loads(raw)["workloads"]
        assert row["requirements"] == calculate(path, **BUDGET)
        assert row["capacity"] == plan(path, **BUDGET)
        assert row["capacity"]["source"]["sha256"] == hashlib.sha256(raw).hexdigest()
        assert row["capacity"]["source"]["inventory_utc"] == row["inventory"]["completed_utc"]
        assert row["requirements"]["declared"]["workers"] == 3
    assert data["observations"]["2"]["capacity"]["available"]["max_instances"] == 1
    assert data["observations"]["4"]["capacity"]["available"]["max_instances"] is None


def test_no_reread_or_live_work(inputs, monkeypatch):
    original = Path.open
    opened = []

    def once(path, *args, **kwargs):
        assert path in inputs and path not in opened
        opened.append(path)
        return original(path, *args, **kwargs)

    def forbidden(*args, **kwargs):
        pytest.fail("unexpected live operation")

    monkeypatch.setattr(Path, "open", once)
    monkeypatch.setattr(perf, "measure", forbidden)
    monkeypatch.setattr(perf, "inventory", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    engine.build_report(*inputs, **BUDGET)
    assert opened == inputs


def cli(paths, *args):
    return subprocess.run([sys.executable, "-m", "holosim.hardware_engine", *paths, *args],
                          capture_output=True, timeout=30)


@pytest.mark.parametrize("short", [True, False])
def test_cli(inputs, short):
    before = [path.read_bytes() for path in inputs]
    args = ["--ram-mib", "4", "--gpu-mib", "1"]
    if short:
        args.append("--summary")
    result = cli(inputs, *args)
    assert result.returncode == 0, result.stderr
    assert result.stdout == cli(list(reversed(inputs)), *args).stdout
    assert before == [path.read_bytes() for path in inputs]
    data = json.loads(result.stdout)
    assert data["write_authority"] == data["execution_authority"] == "NONE"
    assert data["truth_claimed"] is data["accepted"] is False
    if short:
        assert "measurements" not in data["observations"]["2"]
        assert data["benchmarks"]["integer"]["suggested_workers"] == 4
        unknown = data["observations"]["4"]["available"]
        assert unknown["unknown_resources"] == ["single_gpu"]
        assert unknown["known_upper_bound"] == 2 and unknown["max_instances"] is None
    else:
        assert data == engine.build_report(*inputs, ram_mib=4, gpu_mib=1)


@pytest.mark.parametrize("case", ["duplicate", "malformed", "oversize", "speedup",
                                  "authority", "volume", "gpu", "context", "same", "budget"])
def test_no_partial_summary(inputs, case):
    first, second = inputs
    data = json.loads(second.read_bytes())
    if case == "speedup":
        data["workloads"]["copy"]["speedup"] = 9.0
    if case == "authority":
        data["inventory_before"]["accepted"] = 0
    if case == "volume":
        data["inventory_before"]["working_volume"]["available_bytes"] = -1
    if case == "gpu":
        data["inventory_before"]["nvidia_smi"] = [{"name": "missing memory"}]
    if case == "context":
        data["inventory_before"]["logical_processors"] = 8
    raw = json.dumps(data).encode()
    if case == "duplicate":
        raw = b'{"version":1,' + raw[1:]
    if case == "oversize":
        raw += b" " * 1048576
    if case == "malformed":
        raw = b"not JSON"
    second.write_bytes(raw)
    result = cli([first, first if case == "same" else second],
                 "--summary", "--ram-mib", "0" if case == "budget" else "1")
    assert result.returncode == 1 and not result.stdout
    assert b"hardware report unavailable" in result.stderr and b"Traceback" not in result.stderr
