import json
import subprocess
import sys

import pytest

from holosim import hardware_performance as perf


@pytest.mark.parametrize("workers,repeats", [
    (1, 3), (3, 3), (5, 5), (2.0, 5), (2, True), (2, 2), (4, 21),
])
def test_limits_before_observation(monkeypatch, workers, repeats):
    monkeypatch.setattr(perf, "inventory", lambda: pytest.fail("unexpected probe"))
    with pytest.raises(ValueError):
        perf.measure(workers=workers, repeats=repeats)


def test_summary_uses_elapsed_time_and_retains_outliers():
    samples = [{"elapsed_ns": t} for t in (100, 4000, 200, 300)]
    result = perf._summary(1000, samples)
    assert result["median_ns"] == 250
    assert result["median_absolute_deviation_ns"] == 100
    assert result["units_per_second_at_median"] == 4_000_000_000
    assert result["samples"] == samples


@pytest.mark.parametrize("end", [0, 1])
def test_invalid_time_is_not_throughput(monkeypatch, end):
    class Pool:
        def map(self, *args):
            return [(1, 42)] * 4

    ticks = iter([1, end])
    monkeypatch.setattr(perf.time, "perf_counter_ns", lambda: next(ticks))
    with pytest.raises(ValueError):
        perf._batch(Pool(), "integer")


def test_inconsistent_results_rejected(monkeypatch):
    from contextlib import nullcontext

    monkeypatch.setattr(perf, "inventory", lambda: {})
    monkeypatch.setattr(perf, "ProcessPoolExecutor", lambda **kwargs: nullcontext())
    results = iter([[1] * 4, [2] * 4])
    monkeypatch.setattr(perf, "_batch", lambda *_: (100, 1, next(results)))
    with pytest.raises(ValueError, match="inconsistent results"):
        perf.measure()


def test_spawned_workloads_and_measurement_contract():
    result = subprocess.run(
        [sys.executable, "-m", "holosim.hardware_performance", "--workers", "2", "--repeats", "3"],
        capture_output=True, check=True, timeout=150,
    )
    data = json.loads(result.stdout)
    assert data["conditions"]["worker_order"] == [1, 2]
    assert data["inventory_before"]["type"] == "hardware_inventory"
    assert data["accepted"] is data["truth_claimed"] is False
    assert data["write_authority"] == data["execution_authority"] == "NONE"
    workloads = data["workloads"]
    assert set(workloads) == {"integer", "read_sum", "write_fill", "copy", "sha256"}
    assert workloads["integer"]["reference_results"][0] == 4186952112
    assert workloads["read_sum"]["reference_results"] == [534773760] * 4
    assert workloads["write_fill"]["reference_results"] == [30, 32, 34, 36]
    assert workloads["copy"]["reference_results"] == [255] * 4
    assert workloads["sha256"]["reference_results"] == [
        "341aacac661ccb210720bedaa9ead5d668fe5ea41a73532fc147c71e34040df1"
    ] * 4
    for kind, expected in {"integer": 600000, "read_sum": 16, "write_fill": 256,
                           "copy": 256, "sha256": 64}.items():
        row = workloads[kind]
        assert row["units_per_batch"] == (expected if kind == "integer" else expected * 1024**2)
        runs = row["runs"]
        assert row["speedup"] == runs["1"]["median_ns"] / runs["2"]["median_ns"]
        for count in ("1", "2"):
            samples = runs[count]["samples"]
            assert len(samples) == 3
            assert all(1 <= s["participating_processes"] <= int(count) for s in samples)
            assert all(s["elapsed_ns"] > 0 for s in samples)
            assert runs[count] == perf._summary(row["units_per_batch"], samples)
