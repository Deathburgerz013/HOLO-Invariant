"""Calculate resource minimums for identical copies of a saved workload profile."""

import argparse
import json

from holosim.hardware_requirements import (
    _FLAGS, _check, _gpu, _integer, _load, _margin, _memory, _validate_budget, load_profile,
)


def _scale(value, instances):
    if value is None:
        return None
    amount = value * instances
    _check(_integer(amount, 1), "target requirement outside signed 64-bit range")
    return amount


def _comparison(inv, target, basis):
    resources = {}
    for key in ("physical_cores", "logical_processors"):
        resources[key] = _margin(target[key], inv[key])
    for key in ("ram", "working_volume"):
        resources[key] = _memory(target[key + "_bytes"], inv.get(key))[basis]

    required = target["single_gpu_bytes"]
    devices = _gpu(required, inv["nvidia_smi"])["reported_devices"]
    rows = [dict(index=d["index"], name=d["name"], **d[basis]) for d in devices]
    statuses = {d["status"] for d in rows}
    if required is None:
        status = "NOT_SPECIFIED"
    elif "MEETS" in statuses:
        status = "MEETS"
    elif statuses == {"DEFICIT"}:
        status = "DEFICIT"
    else:
        status = "UNKNOWN"
    resources["single_gpu"] = dict(status=status, devices=rows)
    deficits = [k for k, v in resources.items() if v["status"] == "DEFICIT"]
    unknown = [k for k, v in resources.items() if v["status"] == "UNKNOWN"]
    return dict(status="DEFICIT" if deficits else "UNKNOWN" if unknown else "MEETS",
                deficit_resources=deficits, unknown_resources=unknown, resources=resources)


def calculate_target(profile, instances, path=None):
    """Scale the entire per-copy budget, optionally checking a saved inventory."""
    _check(_integer(instances, 1), "instance count")
    budget, identity = load_profile(profile)
    counts, fixed, per, amounts = _validate_budget(**budget)
    costs = dict(**counts, ram_bytes=amounts["ram"], working_volume_bytes=amounts["storage"],
                 single_gpu_bytes=amounts["gpu"])
    target = {key: _scale(value, instances) for key, value in costs.items()}
    source = available = total = None
    if path is not None:
        inv, source = _load(path)
        available = _comparison(inv, target, "available")
        total = _comparison(inv, target, "total")
    return dict(
        type="hardware_target_requirements", version=1, check="DECLARED_CAPACITY_ONLY",
        profile_source=identity, source=source, instances=instances,
        per_instance=dict(workers=budget.get("workers", 1), **counts,
                          fixed_mib=fixed, per_worker_mib=per),
        required=target, available=available, total=total,
        interpretation_notice=(
            "Each copy pays its own fixed and worker costs. Null requirements are omitted. "
            "Null comparisons mean no inventory supplied. CPU counts describe topology only. "
            "One reported NVIDIA device must fit all copies. No pooling. Saved readings "
            "can change. No allocation, compatibility, performance or purchase advice implied."
        ), **_FLAGS,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("path", nargs="?", help="optional saved inventory or performance JSON")
    parser.add_argument("--profile", required=True, action="append")
    parser.add_argument("--instances", required=True, type=int, action="append")
    args = parser.parse_args()
    try:
        _check(len(args.profile) == len(args.instances) == 1, "repeated target argument")
        result = calculate_target(args.profile[0], args.instances[0], args.path)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"target calculation unavailable: {exc}\n")


if __name__ == "__main__":
    main()
