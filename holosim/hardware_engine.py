"""Compare two saved v1 benchmarks and evaluate one explicit workload budget."""

import json

from holosim._hardware_report import SavedReport
from holosim.hardware_capacity_planning import _from_budget
from holosim.hardware_requirements import _FLAGS, _budget_parser, _with_profile, calculate
from holosim.hardware_workload_comparison import compare


def _observation(snapshot, requirements):
    budget = calculate(snapshot, **requirements)
    # The comparator and requirements calculator have checked this exact input.
    # Project only consumed inventory fields. Do not echo arbitrary metadata.
    report = json.loads(snapshot.raw.decode("utf-8"))
    inv = report["inventory_before"]
    inventory = {k: inv[k] for k in (
        "completed_utc", "cpu_models", "physical_cores", "logical_processors",
        "ram", "working_volume",
    )}
    devices = inv["nvidia_smi"]
    inventory["nvidia_smi"] = None if devices is None else [
        {"name": device["name"], "memory": device["memory"]} for device in devices
    ]
    return dict(inventory=inventory, measurements=report["workloads"],
                conditions=report["conditions"], requirements=budget,
                capacity=_from_budget(budget))


def build_report(first, second, **requirements):
    """Use the same captured bytes for comparison, measurements and both plans."""
    inputs = [SavedReport.capture(path) for path in (first, second)]
    comparison = compare(*inputs)
    by_hash = {snapshot.sha256: snapshot for snapshot in inputs}
    observations = {
        key: _observation(by_hash[source["sha256"]], requirements)
        for key, source in comparison["sources"].items()
    }
    return dict(
        type="hardware_engine_report", version=1,
        check="INTERNAL_CONSISTENCY_AND_DECLARED_CAPACITY_ONLY",
        comparison=comparison, observations=observations,
        interpretation_notice=(
            "Keys 2 and 4 identify benchmark pools. Each plan uses its own inventory "
            "and the same declared workload. Benchmark suggestions do not set workers. "
            "No proof of origin, same machine, current availability, workload success "
            "or optimal performance. No live measurement, allocation or tuning."
        ), **_FLAGS,
    )


def _summary(report):
    comparison = report["comparison"]
    observations = {}
    for key, item in report["observations"].items():
        budget = item["requirements"]
        plan = item["capacity"]
        observations[key] = dict(source=budget["source"], **{
            basis: {field: plan[basis][field] for field in (
                "max_instances", "known_upper_bound", "known_limiting_resources",
                "unknown_resources",
            )} for basis in ("available", "total")
        })
    return dict(
        type="hardware_engine_summary", version=report["version"], check=report["check"],
        per_instance=report["observations"]["2"]["requirements"]["declared"],
        benchmarks={name: dict(suggested_workers=row["suggested_workers"], reason=row["reason"])
                    for name, row in comparison["workloads"].items()},
        observations=observations, interpretation_notice=report["interpretation_notice"],
        **_FLAGS,
    )


def main():
    parser = _budget_parser(__doc__, source_help="first saved v1 benchmark JSON")
    parser.add_argument("second", help="other saved v1 benchmark JSON (one 2 and one 4)")
    parser.add_argument("--summary", action="store_true", help="emit a shorter JSON view")
    args = vars(parser.parse_args())
    summary = args.pop("summary")
    path = args.pop("path")
    try:
        report = _with_profile(build_report, first=path, **args)
        result = _summary(report) if summary else report
        if summary and "profile_source" in report:
            result["profile_source"] = report["profile_source"]
        output = json.dumps(result, indent=2, allow_nan=False)
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"hardware report unavailable: {exc}\n")
    print(output)


if __name__ == "__main__":
    main()
