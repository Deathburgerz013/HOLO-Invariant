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


def _hardware_cli(module, *args):
    return subprocess.run([sys.executable, "-m", "holosim.hardware_" + module, *args],
                          capture_output=True, timeout=30)


def test_profile_round_trip(inputs, tmp_path):
    target = tmp_path / "shared profile.json"
    flags = ["--workers", "3", "--ram-mib", "1", "--ram-per-worker-mib", "1",
             "--gpu-mib", "1", "--physical-cores", "2", "--storage-mib", "10"]
    created = _hardware_cli("workload_profile", "--output", target, *flags)
    assert created.returncode == 0, created.stderr
    raw = target.read_bytes()
    assert json.loads(raw)["budget"]["workers"] == 3
    assert _hardware_cli("workload_profile", "--output", target, "--ram-mib", "2").returncode == 1
    for module, paths in (("requirements", inputs[:1]), ("capacity_planning", inputs[:1]),
                          ("engine", inputs), ("engine", [*reversed(inputs), "--summary"])):
        direct = _hardware_cli(module, *paths, *flags)
        saved = _hardware_cli(module, *paths, "--profile", target)
        assert saved.returncode == direct.returncode == 0, saved.stderr
        result = json.loads(saved.stdout)
        assert result.pop("profile_source") == dict(
            type="hardware_workload_profile", version=1, sha256=hashlib.sha256(raw).hexdigest())
        assert result == json.loads(direct.stdout)
        for override in ("--workers", "--gpu-per-worker-mib", "--physical-cores"):
            bad = _hardware_cli(module, *paths, "--profile", target, override,
                                "0" if override.endswith("mib") else "1")
            assert bad.returncode == 1 and not bad.stdout and b"Traceback" not in bad.stderr
    assert target.read_bytes() == raw


@pytest.mark.parametrize("flags", [
    [], ["--workers", "0", "--ram-mib", "1"], ["--gpu-per-worker-mib", "1"],
    ["--storage-mib", str(2**43)], ["--logical-processors", "-1"],
])
def test_bad_profile_never_created(tmp_path, flags):
    target = tmp_path / "bad.json"
    proc = _hardware_cli("workload_profile", "--output", target, *flags)
    assert proc.returncode == 1 and not proc.stdout and not target.exists()


@pytest.mark.parametrize("change", [
    {"version": True}, {"type": "hardware_inventory"}, {"accepted": 0},
    {"execution_authority": "RUN"}, {"truth_claimed": True}, {"write_authority": "WRITE"},
    {"extra": 1}, {"budget": []}, {"budget": {}}, {"budget": {"ram_mib": True}},
    {"budget": {"ram_mib": 1.0}}, {"budget": {"gpu_mib": None, "ram_mib": 1}},
    {"budget": {"ram_mib": 1, "path": "elsewhere"}}, {"budget": {"gpu_mib": 2**43}},
    {"budget": {"ram_mib": float("nan")}},
    pytest.param(b"[" * 2000, id="deep-nesting"),
    pytest.param(b" " * (1024**2 + 1), id="over-1-mib"),
    b"\xff",
    b'{"budget":{"workers":1,"workers":2}}',
])
def test_reject_invalid_profiles(tmp_path, change):
    from holosim.hardware_requirements import load_profile

    path = tmp_path / "invalid.json"
    obj = dict(type="hardware_workload_profile", version=1, budget=BUDGET, **comparator._DENIED)
    path.write_bytes(change if isinstance(change, bytes) else json.dumps(obj | change).encode())
    with pytest.raises(ValueError):
        load_profile(path)


def test_profile_read_once_and_exact_digest(tmp_path, monkeypatch):
    from holosim.hardware_requirements import load_profile

    path = tmp_path / "profile.json"
    obj = dict(type="hardware_workload_profile", version=1, budget={"ram_mib": 1},
               **comparator._DENIED)
    raw = json.dumps(obj).encode() + b" \r\n"
    path.write_bytes(raw)
    original = Path.open
    calls = []

    def track(self, *args, **kwargs):
        calls.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", track)
    budget, identity = load_profile(path)
    assert calls == [path] and budget == {"ram_mib": 1}
    assert identity["sha256"] == hashlib.sha256(raw).hexdigest()


def test_duplicate_profile_and_nested_key_fail_closed(inputs, tmp_path):
    path = tmp_path / "profile.json"
    obj = dict(type="hardware_workload_profile", version=1, budget={"ram_mib": 1},
               **comparator._DENIED)
    raw = json.dumps(obj)
    path.write_bytes(raw.encode())
    repeated = _hardware_cli("engine", *inputs, "--profile", path, "--profile", path)
    assert repeated.returncode == 1 and not repeated.stdout
    path.write_bytes(raw.replace('"ram_mib": 1', '"ram_mib": 1, "ram_mib": 2').encode())
    bad = _hardware_cli("engine", *inputs, "--summary", "--profile", path)
    assert bad.returncode == 1 and not bad.stdout and b"duplicate JSON key" in bad.stderr
