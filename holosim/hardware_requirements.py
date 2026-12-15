"""Compare declared workload budgets with a saved inventory. No workload is run."""

import argparse
from datetime import datetime, timedelta
import json

from holosim._hardware_report import SavedReport
from holosim.hardware_inventory import _capacity

_MIB = 1024**2
_MAX = 2**63 - 1
_FLAGS = dict(accepted=False, truth_claimed=False, write_authority="NONE", execution_authority="NONE")
_COUNTS = ("physical_cores", "logical_processors")
_MEMORY = ("ram", "storage", "gpu")


def _check(ok, field):
    if not ok:
        raise ValueError(f"invalid {field}")


def _integer(n, low=0):
    return type(n) is int and low <= n <= _MAX


def _unique(pairs):
    obj = dict(pairs)
    _check(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def _envelope(obj, kind):
    _check(isinstance(obj, dict) and obj.get("type") == kind
           and type(obj.get("version")) is int and obj["version"] == 1, kind)
    for key, expected in _FLAGS.items():
        _check(type(obj.get(key)) is type(expected) and obj[key] == expected, key)


def _load(path):
    snapshot = SavedReport.capture(path)
    try:
        obj = json.loads(snapshot.raw.decode("utf-8"), object_pairs_hook=_unique)
        json.dumps(obj, allow_nan=False)
    except RecursionError as exc:
        raise ValueError("excessive JSON nesting") from exc
    _check(isinstance(obj, dict), "source")
    inv = obj
    if obj.get("type") == "hardware_performance":
        _envelope(obj, "hardware_performance")
        inv = obj.get("inventory_before")
    _envelope(inv, "hardware_inventory")
    stamp = inv.get("completed_utc")
    _check(isinstance(stamp, str) and stamp.endswith("+00:00")
           and datetime.fromisoformat(stamp).utcoffset() == timedelta(0), "inventory timestamp")
    for k in _COUNTS:
        _check(k in inv and (inv[k] is None or _integer(inv[k], 1)), k)
    _check("nvidia_smi" in inv, "missing nvidia_smi")
    devices = inv["nvidia_smi"]
    _check(devices is None or isinstance(devices, list), "nvidia_smi")
    for device in devices or []:
        _check(isinstance(device, dict) and isinstance(device.get("name"), str)
               and device["name"].strip(), "GPU name")
    source = dict(type=obj["type"], sha256=snapshot.sha256, inventory_utc=stamp)
    return inv, source


def _margin(required, observed):
    status = "NOT_SPECIFIED" if required is None else "UNKNOWN"
    headroom = deficit = None
    if required is not None and observed is not None:
        headroom = max(0, observed - required)
        deficit = max(0, required - observed)
        status = "DEFICIT" if deficit else "MEETS"
    return dict(observed=observed, status=status, headroom=headroom, deficit=deficit)


def _memory(required, capacity):
    _check(isinstance(capacity, dict) and set(capacity) == {
        "total_bytes", "available_bytes", "available_percent"}, "capacity fields")
    total = capacity["total_bytes"]
    free = capacity["available_bytes"]
    percent = capacity["available_percent"]
    _check(total is None or _integer(total, 1), "total bytes")
    _check(free is None or (_integer(free) and (total is None or free <= total)), "available bytes")
    _check((percent is None or type(percent) in (int, float))
           and capacity == _capacity(total, free), "capacity percentage")
    return dict(unit="bytes", required=required, available=_margin(required, free),
                total=_margin(required, total))


def _gpu(required, devices):
    rows = [dict(index=i, name=d["name"], **_memory(required, d.get("memory")))
            for i, d in enumerate(devices or [])]
    statuses = {row["available"]["status"] for row in rows}
    if required is None:
        status = "NOT_SPECIFIED"
    elif "MEETS" in statuses:
        status = "MEETS"
    elif statuses == {"DEFICIT"}:
        status = "DEFICIT"
    else:
        status = "UNKNOWN"
    return dict(required_bytes=required, reported_devices=rows,
                any_reported_device_available=status)


def _validate_budget(*, workers=1, physical_cores=None, logical_processors=None,
              ram_mib=None, storage_mib=None, gpu_mib=None,
              ram_per_worker_mib=0, storage_per_worker_mib=0, gpu_per_worker_mib=0):
    _check(_integer(workers, 1), "workers")
    counts = dict(physical_cores=physical_cores, logical_processors=logical_processors)
    for name, value in counts.items():
        _check(value is None or _integer(value, 1), name)
    fixed = dict(ram=ram_mib, storage=storage_mib, gpu=gpu_mib)
    per = dict(ram=ram_per_worker_mib, storage=storage_per_worker_mib, gpu=gpu_per_worker_mib)
    _check(any(v is not None for v in (*counts.values(), *fixed.values())), "empty workload")
    required = {}
    for name, base in fixed.items():
        extra = per[name]
        _check(_integer(extra), name)
        if base is None:
            _check(extra == 0, f"{name} per-worker amount without a fixed amount")
            required[name] = None
        else:
            _check(_integer(base), name)
            amount = (base + workers * extra) * _MIB
            _check(_integer(amount, 1), f"{name} byte requirement")
            required[name] = amount
    return counts, fixed, per, required


def calculate(path, *, workers=1, physical_cores=None, logical_processors=None,
              ram_mib=None, storage_mib=None, gpu_mib=None,
              ram_per_worker_mib=0, storage_per_worker_mib=0, gpu_per_worker_mib=0):
    """Compare explicit CPU minima and fixed plus per-worker memory budgets."""
    counts, fixed, per, required = _validate_budget(
        workers=workers, physical_cores=physical_cores, logical_processors=logical_processors,
        ram_mib=ram_mib, storage_mib=storage_mib, gpu_mib=gpu_mib,
        ram_per_worker_mib=ram_per_worker_mib, storage_per_worker_mib=storage_per_worker_mib,
        gpu_per_worker_mib=gpu_per_worker_mib)
    inv, source = _load(path)
    return dict(
        type="hardware_requirements", version=1, source=source,
        check="DECLARED_CAPACITY_ONLY",
        declared=dict(workers=workers, **counts, fixed_mib=fixed, per_worker_mib=per),
        topology={k: dict(required=v, **_margin(v, inv[k])) for k, v in counts.items()},
        ram=_memory(required["ram"], inv.get("ram")),
        working_volume=_memory(required["storage"], inv.get("working_volume")),
        single_gpu=_gpu(required["gpu"], inv["nvidia_smi"]),
        interpretation_notice=(
            "Declared budgets only. Counts describe topology, not idle CPU. "
            "GPU scope is limited to reported NVIDIA devices. No pooling. "
            "Snapshot values can change. No origin, benchmark validation, "
            "workload success, performance or upgrade need inferred."
        ), **_FLAGS,
    )


_PROFILE_TYPE = "hardware_workload_profile"
_FIELDS = ("workers", *_COUNTS, *(f"{k}_mib" for k in _MEMORY),
           *(f"{k}_per_worker_mib" for k in _MEMORY))


def _add_budget_flags(parser):
    for field in _FIELDS:
        parser.add_argument("--" + field.replace("_", "-"), type=int,
                            default=argparse.SUPPRESS)


def _budget_parser(description, *, source_help="saved v1 inventory or performance JSON"):
    parser = argparse.ArgumentParser(description=description, allow_abbrev=False)
    parser.add_argument("path", help=source_help)
    parser.add_argument("--profile", action="append", help="saved v1 workload JSON instead of budget flags")
    _add_budget_flags(parser)
    return parser


def load_profile(path):
    """Bind a closed, integer-only budget to the exact bytes read once."""
    snapshot = SavedReport.capture(path)
    try:
        obj = json.loads(snapshot.raw.decode("utf-8"), object_pairs_hook=_unique)
    except RecursionError as exc:
        raise ValueError("profile nesting too deep") from exc
    _envelope(obj, _PROFILE_TYPE)
    _check(set(obj) == {"type", "version", "budget", *_FLAGS}, "profile fields")
    budget = obj["budget"]
    _check(isinstance(budget, dict) and set(budget) <= set(_FIELDS)
           and all(type(v) is int for v in budget.values()), "profile budget")
    _validate_budget(**budget)
    return budget, dict(type=_PROFILE_TYPE, version=1, sha256=snapshot.sha256)


def _with_profile(evaluate, **args):
    path = args.pop("profile", None)
    if path is None:
        return evaluate(**args)
    _check(not set(args).intersection(_FIELDS), "profile combined with budget flags")
    _check(len(path) == 1, "multiple profiles")
    budget, source = load_profile(path[0])
    result = evaluate(**args, **budget)
    result["profile_source"] = source
    return result


def main():
    parser = _budget_parser(__doc__)
    try:
        result = _with_profile(calculate, **vars(parser.parse_args()))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"calculation unavailable: {exc}\n")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
