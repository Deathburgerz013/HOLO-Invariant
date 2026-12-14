"""Synthetic timings exercise decisions, never establish real machine performance."""

from contextlib import nullcontext
import hashlib
import json
import subprocess
import sys

import pytest

from holosim import hardware_performance as perf
from holosim import hardware_workload_comparison as comparison


@pytest.fixture
def pair(tmp_path, monkeypatch):
    env = perf._environment_identity()
    inv = dict(type="hardware_inventory", version=1, os=env["operating_system"],
               release=env["operating_system_release"], architecture=env["machine"],
               cpu_models=["test CPU"], physical_cores=4, logical_processors=8,
               completed_utc="2026-01-01T00:00:00+00:00", ram=comparison._capacity(100, 30),
               **comparison._DENIED)
    monkeypatch.setattr(perf, "inventory", lambda: inv)
    monkeypatch.setattr(perf, "ProcessPoolExecutor", lambda **kw: nullcontext(kw["max_workers"]))
    paths = []
    for size in (2, 4):
        def batch(count, kind):
            times = {"integer": (100, 60, 30), "read_sum": (100, 30, 30),
                     "write_fill": (100, 40, 120), "copy": (100, 120, 150),
                     "sha256": (100, 50, 25)}
            elapsed = times[kind][count // 2]
            if count == 1 and size == 4:
                elapsed += 10
            return elapsed, count, comparison._REFERENCE[kind]

        monkeypatch.setattr(perf, "_batch", batch)
        path = tmp_path / f"{size}.json"
        path.write_text(json.dumps(perf.measure(workers=size, repeats=3)), encoding="utf-8")
        paths.append(path)
    return paths


def test_comparison_cli(pair):
    before = [p.read_bytes() for p in pair]
    result = subprocess.run([sys.executable, "-m", "holosim.hardware_workload_comparison",
                             *reversed(pair)], capture_output=True, timeout=30, check=True)
    data = json.loads(result.stdout)
    assert comparison.compare(*pair) == data
    assert [p.read_bytes() for p in pair] == before
    assert data["sources"]["2"]["sha256"] == hashlib.sha256(before[0]).hexdigest()
    assert data["accepted"] is data["truth_claimed"] is False
    assert data["execution_authority"] == data["write_authority"] == "NONE"
    rows = data["workloads"]
    assert {k: v["suggested_workers"] for k, v in rows.items()} == {
        "integer": 4, "read_sum": None, "write_fill": 2, "copy": 1, "sha256": 4}
    assert rows["read_sum"]["reason"] == "TIED_MEDIANS"
    assert rows["read_sum"]["lowest_median_workers"] == [2, 4]
    reports = rows["integer"]["by_report"]
    assert reports["2"]["speedup"] == 100 / 60
    assert reports["4"]["speedup"] == 110 / 30
    assert reports["2"]["elapsed_change_percent"] == pytest.approx(-40)
    assert rows["copy"]["by_report"]["2"]["elapsed_change_percent"] == pytest.approx(20)


def test_uncertainty(pair):
    data = json.loads(pair[1].read_bytes())
    rows = data["workloads"]
    run = rows["integer"]["runs"]["4"]
    run["samples"][0]["elapsed_ns"] = 60
    rows["sha256"]["runs"]["4"]["samples"][1]["participating_processes"] = 3
    # The second baseline alone overlaps the two-worker copy samples.
    rows["copy"]["runs"]["1"]["samples"][0]["elapsed_ns"] = 121
    pair[1].write_text(json.dumps(data))
    result = comparison.compare(*pair)["workloads"]
    for k in ("integer", "copy"):
        assert result[k]["reason"] == "OVERLAPPING_RANGES"
        assert result[k]["suggested_workers"] is None
    assert result["sha256"]["reason"] == "PARTIAL_PARTICIPATION"
    assert result["sha256"]["suggested_workers"] is None


@pytest.mark.parametrize("field,value", [
    ("type", "other"), ("version", True), ("accepted", 0), ("write_authority", "WRITE"),
    ("inventory_before.truth_claimed", 0), ("inventory_before.cpu_models", None),
    ("inventory_before.logical_processors", 12), ("inventory_before.ram.available_bytes", 200),
    ("environment.python_version", "different"), ("conditions.repeats", 2),
    ("conditions.jobs_per_batch", 5), ("conditions.worker_order", [True, 2]),
    ("workloads.integer.reference_results", [1] * 4), ("workloads.copy.units_per_batch", 5),
    ("workloads.integer.runs.2.median_ns", 50), ("workloads.integer.speedup", 9),
    ("workloads.copy.runs.1.median_absolute_deviation_ns", False),
    ("workloads.sha256.runs.2.units_per_second_at_median", 1.1),
    ("workloads.read_sum.runs.2.samples", []), ("workloads.write_fill.runs.2.samples.0.elapsed_ns", 0),
    ("workloads.sha256.runs.2.samples.1.participating_processes", 3),
    ("workloads.integer.runs.1.samples.2.elapsed_ns", True), ("workloads", None),
])
def test_reject_modified_reports(pair, field, value):
    data = json.loads(pair[0].read_bytes())
    obj = data
    *keys, last = field.split(".")
    for key in keys:
        obj = obj[int(key) if isinstance(obj, list) else key]
    obj[last] = value
    pair[0].write_text(json.dumps(data))
    with pytest.raises(ValueError):
        comparison.compare(*pair)


def test_fail_without_partial_output(pair):
    with pytest.raises(ValueError):
        comparison.compare(pair[0], pair[0])
    raw = pair[1].read_bytes()
    pair[1].write_bytes(b'{"version":1,' + raw[1:])
    result = subprocess.run([sys.executable, "-m", "holosim.hardware_workload_comparison", *pair],
                            capture_output=True, timeout=30)
    assert result.returncode == 1 and not result.stdout and b"duplicate" in result.stderr
    for bad in (b" " * 1048576 + raw, b"\xff", raw.replace(b'100', b'NaN', 1)):
        pair[1].write_bytes(bad)
        with pytest.raises(ValueError):
            comparison.compare(*pair)
