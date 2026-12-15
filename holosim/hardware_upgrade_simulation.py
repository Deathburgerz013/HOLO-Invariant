"""Compare total instance ceilings for a saved profile and hypothetical replacements."""

import argparse
from copy import deepcopy
import json

from holosim.hardware_capacity_planning import _scenario
from holosim.hardware_requirements import (
    _FLAGS, _MIB, _check, _integer, calculate, load_profile,
)


def _summary(scenario):
    return {key: scenario[key] for key in (
        "status", "max_instances", "known_upper_bound",
        "known_limiting_resources", "unknown_resources",
    )}


def simulate(path, profile, *, ram_mib=None, storage_mib=None, gpu_mib=None):
    """Compare absolute totals. Never carry free readings into the hypothetical case."""
    replacements = {}
    for key, amount in (("ram", ram_mib), ("working_volume", storage_mib),
                        ("single_gpu", gpu_mib)):
        if amount is not None:
            _check(_integer(amount, 1) and _integer(amount * _MIB, 1), key)
            replacements[key] = amount * _MIB
    _check(replacements, "empty replacement set")
    requirements, identity = load_profile(profile)
    budget = calculate(path, **requirements)
    original = _scenario(budget, "total")
    resources = original["resources"]
    # Reuse the planner's limit and tie rules. Only total inputs are consulted.
    model = deepcopy(budget)
    for key, value in replacements.items():
        if key == "single_gpu":
            _check(model[key]["required_bytes"] is not None, "GPU absent from profile")
            model[key]["reported_devices"] = [
                dict(index=0, name="hypothetical", total=dict(observed=value))
            ]
        else:
            _check(model[key]["required"] is not None, f"{key} absent from profile")
            model[key]["total"]["observed"] = value
    proposed = _scenario(model, "total")
    before, after = original["max_instances"], proposed["max_instances"]
    delta = None if before is None or after is None else after - before
    return dict(
        type="hardware_upgrade_simulation", version=1, check="HYPOTHETICAL_TOTAL_CAPACITY_ONLY",
        source=budget["source"], profile_source=identity, per_instance=budget["declared"],
        saved_totals=dict(
            physical_cores=resources["physical_cores"]["observed"],
            logical_processors=resources["logical_processors"]["observed"],
            ram_bytes=resources["ram"]["observed"],
            working_volume_bytes=resources["working_volume"]["observed"],
            gpu_device_bytes=[d["observed"] for d in original["single_gpu"]["devices"]],
        ),
        replacement_bytes=replacements, baseline_total=_summary(original),
        hypothetical_total=_summary(proposed), instance_delta=delta,
        interpretation_notice=(
            "Absolute replacements, not additions. Unchanged totals and CPU topology "
            "come from the saved inventory. A GPU replacement substitutes one device "
            "for the entire reported set. No pooling. Null delta means unresolved. "
            "No prediction of free capacity, compatibility, performance or workload "
            "success. No purchase recommendation, allocation or hardware change."
        ), **_FLAGS,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("path", help="saved v1 inventory or performance report")
    parser.add_argument("--profile", required=True, action="append")
    for resource in ("ram", "storage", "gpu"):
        parser.add_argument(f"--new-{resource}-mib", dest=f"{resource}_mib",
                            action="append", type=int, help="absolute replacement total in MiB")
    args = vars(parser.parse_args())
    path = args.pop("path")
    try:
        values = {}
        for key, items in args.items():
            if items is not None:
                _check(len(items) == 1, f"repeated {key}")
                values[key] = items[0]
        result = simulate(path, **values)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"simulation unavailable: {exc}\n")


if __name__ == "__main__":
    main()
