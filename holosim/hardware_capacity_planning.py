"""Count whole copies of one budget against saved capacity, without allocating."""

import json

from holosim.hardware_requirements import _FLAGS, _budget_parser, _with_profile, calculate


def _resource(observed, cost, unit):
    limit = None
    if cost is None:
        status = "NOT_SPECIFIED"
    elif observed is None:
        status = "UNKNOWN"
    else:
        status = "KNOWN"
        limit = observed // cost
    return dict(unit=unit, observed=observed, per_instance=cost, status=status,
                max_instances=limit, remaining=None)


def _single_gpu(gpu, basis):
    cost = gpu["required_bytes"]
    devices = [
        dict(index=d["index"], name=d["name"], **_resource(d[basis]["observed"], cost, "bytes"))
        for d in gpu["reported_devices"]
    ]
    # Each device is an alternative placement for the entire group.
    known = [d["max_instances"] for d in devices if d["max_instances"] is not None]
    best = max(known, default=None)
    complete = bool(known) and len(known) == len(devices)
    status = "NOT_SPECIFIED" if cost is None else ("KNOWN" if complete else "UNKNOWN")
    return dict(status=status, per_instance_bytes=cost, devices=devices,
                best_observed_instances=best, max_instances=best if complete else None)


def _scenario(budget, basis):
    resources = {key: _resource(row["observed"], row["required"], "count")
                 for key, row in budget["topology"].items()}
    for key in ("ram", "working_volume"):
        row = budget[key]
        resources[key] = _resource(row[basis]["observed"], row["required"], "bytes")
    gpu = _single_gpu(budget["single_gpu"], basis)
    constraints = dict(resources, single_gpu=gpu)
    unknown = [k for k, r in constraints.items() if r["status"] == "UNKNOWN"]
    limits = {k: r["max_instances"] for k, r in constraints.items() if r["status"] == "KNOWN"}
    ceiling = min(limits.values(), default=None)
    # A zero ceiling is decisive. A measured device can also prove that
    # the host ceiling is reachable even if another device is unknown.
    resolved = (not unknown or ceiling == 0 or
                (unknown == ["single_gpu"] and ceiling is not None
                 and gpu["best_observed_instances"] is not None
                 and gpu["best_observed_instances"] >= ceiling))
    count = ceiling if resolved else None
    limiting = []
    if count is not None:
        limiting = [k for k, n in limits.items() if n == count]
        for row in resources.values():
            if row["status"] == "KNOWN":
                row["remaining"] = row["observed"] - count * row["per_instance"]
        for device in gpu["devices"]:
            if device["status"] == "KNOWN" and device["max_instances"] >= count:
                device["remaining"] = device["observed"] - count * device["per_instance"]
    return dict(status="KNOWN" if resolved else "UNKNOWN", max_instances=count,
                known_upper_bound=ceiling, known_limiting_resources=limiting,
                unknown_resources=unknown, resources=resources, single_gpu=gpu)


def plan(path, **requirements):
    """Apply the same validated per-instance budget to two capacity scenarios."""
    return _from_budget(calculate(path, **requirements))


def _from_budget(budget):
    return dict(
        type="hardware_capacity_plan", version=1, check="DECLARED_CAPACITY_ONLY",
        source=budget["source"], per_instance=budget["declared"],
        available=_scenario(budget, "available"), total=_scenario(budget, "total"),
        interpretation_notice=(
            "Identical instances with no shared costs across instances. CPU counts are "
            "topology ceilings in both scenarios, not idle capacity. All instances use "
            "one reported NVIDIA device if specified. No pooling. Omitted resources are "
            "unconstrained. No allocation, workload success or performance inferred."
        ), **_FLAGS,
    )


def main():
    parser = _budget_parser(__doc__)
    try:
        result = _with_profile(plan, **vars(parser.parse_args()))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"capacity plan unavailable: {exc}\n")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
