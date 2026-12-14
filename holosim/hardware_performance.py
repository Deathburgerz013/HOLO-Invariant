"""Measure fixed CPU and buffer workloads with one and multiple Python processes."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import ctypes
from datetime import datetime, timezone
import hashlib
import json
import multiprocessing as mp
import os
import statistics
import time

from holosim.hardware_inventory import inventory
from holosim.performance import _elapsed_ns, _environment_identity, _require_repeats


_BLOCK = 4 * 1024 * 1024
_JOBS = 4
_ITERATIONS = 150_000
_PASSES = {"integer": 1, "read_sum": 1, "write_fill": 16, "copy": 16, "sha256": 4}


def _initialize(ready):
    # Allocate and touch private buffers before any measured batch.
    global _source, _target
    _source = bytes(range(256)) * (_BLOCK // 256)
    _target = bytearray(b"x") * _BLOCK
    ready.wait(timeout=60)


def _job(kind: str, index: int) -> tuple[int, int | str]:
    passes = _PASSES[kind]
    if kind == "integer":
        value = index
        for _ in range(_ITERATIONS):
            value = (1664525 * value + 1013904223) & 0xFFFFFFFF
    elif kind == "read_sum":
        value = sum(_source)
    elif kind == "write_fill":
        address = ctypes.addressof(ctypes.c_ubyte.from_buffer(_target))
        for step in range(passes):
            ctypes.memset(address, index + step, len(_target))
        value = _target[0] + _target[-1]
    elif kind == "copy":
        destination = memoryview(_target)
        for _ in range(passes):
            destination[:] = _source
        value = _target[0] + _target[-1]
    elif kind == "sha256":
        digest = hashlib.sha256()
        for _ in range(passes):
            digest.update(_source)
        value = digest.hexdigest()
    else:
        raise ValueError("unknown workload")
    return os.getpid(), value


def _batch(pool, kind):
    start = time.perf_counter_ns()
    results = list(pool.map(_job, [kind] * _JOBS, range(_JOBS)))
    elapsed = _elapsed_ns(start, time.perf_counter_ns(), kind)
    if not elapsed:
        raise ValueError("timer resolution insufficient")
    return elapsed, len({pid for pid, _ in results}), [v for _, v in results]


def _summary(units, samples):
    times = [sample["elapsed_ns"] for sample in samples]
    median = statistics.median(times)
    return {
        "samples": samples,
        "median_ns": median,
        "median_absolute_deviation_ns": statistics.median(abs(t - median) for t in times),
        "units_per_second_at_median": units * 1_000_000_000 / median,
    }


_NOTICE = (
    "Python workload observations only. Buffer reuse can include cache effects. "
    "No peak CPU, DRAM bandwidth, GPU performance or workload adequacy inferred."
)


def _workload_specs():
    workloads = {}
    for kind, passes in _PASSES.items():
        workloads[kind] = {
            "unit": "recurrence_steps" if kind == "integer" else "payload_bytes",
            "passes_per_job": passes,
            "units_per_batch": _JOBS * (_ITERATIONS if kind == "integer" else _BLOCK * passes),
            "runs": {},
        }
    return workloads


def _conditions(workers, repeats):
    return {
        "worker_order": [1, workers], "start_method": "spawn",
        "jobs_per_batch": _JOBS, "buffer_bytes": _BLOCK,
        "warmup_batches_per_mode_per_workload": 1, "repeats": repeats,
        "timing": "Parent wall time includes dispatch and results, excludes pool startup.",
    }


def measure(*, workers: int = 2, repeats: int = 5) -> dict:
    """Compare equal work. No peak speed, hardware limit or workload fit inferred."""
    if type(workers) is not int or workers not in (2, 4):
        raise ValueError("workers must be 2 or 4")
    _require_repeats(repeats)
    if repeats < 3:
        raise ValueError("at least three repeats required")
    context = mp.get_context("spawn")
    observed = inventory()
    workloads = _workload_specs()
    for count in (1, workers):
        ready = context.Barrier(count)
        with ProcessPoolExecutor(max_workers=count, mp_context=context,
                                 initializer=_initialize, initargs=(ready,)) as pool:
            for kind, workload in workloads.items():
                _, _, warmup = _batch(pool, kind)
                reference = workload.setdefault("reference_results", warmup)
                if reference != warmup:
                    raise ValueError(f"{kind}: worker results differ")
                samples = []
                for _ in range(repeats):
                    elapsed, active, values = _batch(pool, kind)
                    if values != reference:
                        raise ValueError(f"{kind}: inconsistent results")
                    samples.append({"elapsed_ns": elapsed, "participating_processes": active})
                workload["runs"][str(count)] = _summary(workload["units_per_batch"], samples)
    for workload in workloads.values():
        runs = workload["runs"]
        workload["speedup"] = runs["1"]["median_ns"] / runs[str(workers)]["median_ns"]
    return {
        "type": "hardware_performance",
        "version": 1,
        "environment": _environment_identity(),
        "inventory_before": observed,
        "completed_utc": datetime.now(timezone.utc).isoformat(),
        "conditions": _conditions(workers, repeats),
        "workloads": workloads,
        "interpretation_notice": _NOTICE,
        "truth_claimed": False,
        "accepted": False,
        "write_authority": "NONE",
        "execution_authority": "NONE",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=(2, 4), default=2)
    parser.add_argument("--repeats", type=int, choices=range(3, 21), default=5)
    args = parser.parse_args()
    print(json.dumps(measure(workers=args.workers, repeats=args.repeats), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
