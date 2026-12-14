"""Compare two saved v1 benchmark reports without executing a benchmark."""

import argparse
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path

from holosim import hardware_performance as perf
from holosim.hardware_inventory import _capacity

_DENIED = dict(accepted=False, truth_claimed=False, write_authority="NONE", execution_authority="NONE")
# Ordered v1 warmup results. Comparing two reports alone would miss shared errors.
_REFERENCE = {
    "integer": [4186952112, 360220017, 828455218, 1296690419],
    "read_sum": [534773760] * 4,
    "write_fill": [30, 32, 34, 36],
    "copy": [255] * 4,
    "sha256": ["341aacac661ccb210720bedaa9ead5d668fe5ea41a73532fc147c71e34040df1"] * 4,
}
_LIMIT = 1024 * 1024


def _require(ok, field):
    if not ok:
        raise ValueError(f"invalid or incompatible {field}")


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def _canonical(obj):
    # Distinguish JSON booleans, integers and floats, including nested fields.
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def _integer(n, low=1, high=2**53 - 1):
    return type(n) is int and low <= n <= high


def _context(report):
    env = report["environment"]
    inv = report["inventory_before"]
    for obj in (report, inv):
        _require(all(type(obj[k]) is type(v) and obj[k] == v for k, v in _DENIED.items()),
                 "authority flags")
        stamp = obj["completed_utc"]
        _require(isinstance(stamp, str) and stamp.endswith("+00:00")
                 and datetime.fromisoformat(stamp).utcoffset() == timedelta(0), "UTC")
    _require(inv["type"] == "hardware_inventory" and _integer(inv["version"], 1, 1), "inventory")
    _require(set(env) == {"python_implementation", "python_version", "operating_system",
                          "operating_system_release", "machine", "holosim_version", "clock"}
             and all(isinstance(v, str) and v.strip() for v in env.values())
             and env["clock"] == "time.perf_counter_ns", "environment")
    for key, source in (("os", "operating_system"), ("release", "operating_system_release"),
                        ("architecture", "machine")):
        _require(inv[key] == env[source], key)
    models = inv["cpu_models"]
    _require(isinstance(models, list) and models and
             all(isinstance(s, str) and s.strip() for s in models), "CPU models")
    _require(all(_integer(inv[k]) for k in ("physical_cores", "logical_processors")), "CPU counts")
    ram = inv["ram"]
    total, available = ram["total_bytes"], ram["available_bytes"]
    _require(_integer(total) and (available is None or _integer(available, 0, total))
             and _canonical(ram) == _canonical(_capacity(total, available)), "RAM")
    return dict(environment=env, cpu_models=models, physical_cores=inv["physical_cores"],
                logical_processors=inv["logical_processors"], ram_total_bytes=total)


def _run(run, count, repeats, units):
    samples = run["samples"]
    _require(isinstance(samples, list) and len(samples) == repeats, "sample count")
    for sample in samples:
        _require(set(sample) == {"elapsed_ns", "participating_processes"}
                 and _integer(sample["elapsed_ns"], 1, 2**52)
                 and _integer(sample["participating_processes"], 1, count), "sample")
    expected = perf._summary(units, samples)
    _require(_canonical(expected) == _canonical(run), "timing summary")
    times = [s["elapsed_ns"] for s in samples]
    del expected["samples"]
    return dict(expected, min_ns=min(times), max_ns=max(times),
                min_participants=min(s["participating_processes"] for s in samples))


def _load(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(_LIMIT + 1)
    _require(len(raw) <= _LIMIT, "report size")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    _canonical(data)
    _require(set(data) == {"type", "version", "environment", "inventory_before", "completed_utc",
                           "conditions", "workloads", "interpretation_notice", *_DENIED}
             and data["type"] == "hardware_performance" and _integer(data["version"], 1, 1)
             and data["interpretation_notice"] == perf._NOTICE, "report")
    context = _context(data)
    conditions = data["conditions"]
    workers = conditions["worker_order"][1]
    repeats = conditions["repeats"]
    _require(_integer(workers) and workers in (2, 4) and _integer(repeats, 3, 20)
             and _canonical(conditions) == _canonical(perf._conditions(workers, repeats)), "conditions")
    specs = perf._workload_specs()
    _require(set(data["workloads"]) == set(specs), "workloads")
    rows = {}
    for kind, spec in specs.items():
        row = data["workloads"][kind]
        runs = row["runs"]
        units = spec["units_per_batch"]
        spec.update(reference_results=_REFERENCE[kind], runs=runs, speedup=row["speedup"])
        _require(_canonical(spec) == _canonical(row) and set(runs) == {"1", str(workers)}, kind)
        base = _run(runs["1"], 1, repeats, units)
        parallel = _run(runs[str(workers)], workers, repeats, units)
        ratio = base["median_ns"] / parallel["median_ns"]
        _require(type(row["speedup"]) is float and row["speedup"] == ratio, "speedup")
        rows[kind] = dict(baseline=base, parallel=parallel, speedup=ratio,
                          elapsed_change_percent=100 * (parallel["median_ns"] / base["median_ns"] - 1))
    return workers, context, repeats, rows, dict(sha256=hashlib.sha256(raw).hexdigest(),
                                               completed_utc=data["completed_utc"])


def _rank(kind, two, four):
    # Keep the two independent baseline series. Never pool or invent a baseline.
    modes = {1: [two["baseline"], four["baseline"]], 2: [two["parallel"]], 4: [four["parallel"]]}
    medians = {n: min(r["median_ns"] for r in runs) for n, runs in modes.items()}
    fastest = [n for n, t in medians.items() if t == min(medians.values())]
    reason = "TIED_MEDIANS"
    suggestion = None
    if any(r["min_participants"] < n for n, runs in modes.items() for r in runs):
        reason = "PARTIAL_PARTICIPATION"
    elif len(fastest) == 1:
        n = fastest[0]
        slowest = max(r["max_ns"] for r in modes[n])
        other = min(r["min_ns"] for m, runs in modes.items() if m != n for r in runs)
        reason = "OVERLAPPING_RANGES"
        if slowest < other:
            suggestion, reason = n, "SEPARATED_RANGES"
    spec = perf._workload_specs()[kind]
    return dict(unit=spec["unit"], units_per_batch=spec["units_per_batch"],
                by_report={"2": two, "4": four}, lowest_median_workers=fastest,
                suggested_workers=suggestion, reason=reason)


def compare(first, second):
    """Require matching declared context. Machine identity remains unknown."""
    try:
        reports = sorted((_load(first), _load(second)), key=lambda row: row[0])
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError, RecursionError) as exc:
        raise ValueError("malformed benchmark report") from exc
    a, b = reports
    _require((a[0], b[0]) == (2, 4), "worker pair")
    _require(a[1:3] == b[1:3], "hardware, environment or repeats")
    return dict(type="hardware_workload_comparison", version=1, check="INTERNAL_CONSISTENCY_ONLY",
                context=a[1], repeats=a[2], sources={"2": a[4], "4": b[4]},
                workloads={k: _rank(k, a[3][k], b[3][k]) for k in _REFERENCE},
                interpretation_notice=(
                    "Suggestions describe these samples only. Null means inconclusive. "
                    "No proof of origin, same machine, equal load, future speed or optimality. "
                    "No settings changed."), **_DENIED)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first")
    parser.add_argument("second")
    args = parser.parse_args()
    try:
        result = compare(args.first, args.second)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"comparison unavailable: {exc}\n")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
