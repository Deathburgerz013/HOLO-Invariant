"""Sum declared workload copies and optionally check one saved inventory."""

import argparse
import json
from pathlib import Path

from holosim._hardware_report import SavedReport
from holosim.hardware_requirements import _FLAGS, _check, _integer, _load
from holosim.hardware_target_requirements import _comparison, _scale, calculate_target

_MAX_ENTRIES = 64


def calculate_mixed(workloads, path=None):
    """Count each (profile path, instances) entry, including intentional repeats."""
    _check(isinstance(workloads, (list, tuple)) and 1 <= len(workloads) <= _MAX_ENTRIES,
           "workload list (expected 1 to 64 entries)")
    total_instances = 0
    for item in workloads:
        _check(isinstance(item, (tuple, list)) and len(item) == 2, "workload entry")
        _check(_integer(item[1], 1), "instance count")
        total_instances += item[1]
        _check(_integer(total_instances, 1), "combined instance count")

    profiles = {}
    entries = []
    required = {}
    for index, (profile, count) in enumerate(workloads):
        # Reuse declarations by exact path spelling or captured report bytes.
        _check(isinstance(profile, (str, Path, SavedReport)), "profile path")
        key = profile if isinstance(profile, SavedReport) else str(profile)
        if key not in profiles:
            profiles[key] = calculate_target(profile, 1)
        unit = profiles[key]
        contribution = {}
        for resource, cost in unit["required"].items():
            required.setdefault(resource, None)
            if cost is None:
                contribution[resource] = None
                continue
            amount = _scale(cost, count)
            combined = (required[resource] or 0) + amount
            _check(_integer(combined, 1), f"combined {resource} outside signed 64-bit range")
            contribution[resource] = amount
            required[resource] = combined
        entries.append(dict(index=index, instances=count, profile_source=unit["profile_source"],
                            per_instance=unit["per_instance"], required=contribution))

    source = available = total = None
    if path is not None:
        inv, source = _load(path)
        available = _comparison(inv, required, "available")
        total = _comparison(inv, required, "total")
    return dict(
        type="hardware_mixed_workloads", version=1, check="DECLARED_CAPACITY_ONLY",
        workloads=entries, total_instances=total_instances, required=required,
        source=source, available=available, total=total,
        interpretation_notice=(
            "All entries count, including repeats. Costs add without sharing. Omitted "
            "resources contribute no declared cost and may hide actual needs. CPU counts "
            "are topology constraints. All GPU costs must fit one reported NVIDIA device. "
            "No pooling. Null comparisons mean no inventory supplied. Saved readings can "
            "change. No allocation, compatibility, simultaneous execution or speed inferred."
        ), **_FLAGS,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("path", nargs="?", help="optional saved v1 inventory or performance JSON")
    parser.add_argument("--workload", nargs=2, action="append", required=True,
                        metavar=("PROFILE", "COUNT"), help="repeat for each workload (up to 64)")
    args = parser.parse_args()
    try:
        items = [(profile, int(count)) for profile, count in args.workload]
        result = calculate_mixed(items, args.path)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"mixed calculation unavailable: {exc}\n")


if __name__ == "__main__":
    main()
