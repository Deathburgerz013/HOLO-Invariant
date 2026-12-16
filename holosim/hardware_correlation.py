"""Descriptive phase reports. Labels and workload execution are unverified."""

import json

from holosim._hardware_report import SavedReport
from holosim.hardware_recording import inspect_recording
from holosim.hardware_requirements import _FLAGS, _check, _margin
from holosim.hardware_target_requirements import calculate_target

PHASES = ("baseline", "workload", "recovery")


def _capacity_counts(samples, key, required):
    counts = dict(MEETS=0, DEFICIT=0, UNKNOWN=0, NOT_SPECIFIED=0)
    for row in samples:
        status = _margin(required, row[key]["available_bytes"])["status"]
        counts[status] += 1
    return counts


def describe_phase(phase, profile, instances, recording):
    """Compare each free reading with a fresh copy of the full declared budget."""
    _check(phase in PHASES and type(profile) is str, "phase or profile")
    target = calculate_target(SavedReport(profile.encode()), instances)
    summary = inspect_recording(recording)
    # Reuse the same immutable, verified text. Never reopen a file.
    samples = json.loads(recording)["samples"]
    required = target["required"]
    margins = {
        key: _capacity_counts(samples, key, required[field])
        for key, field in (("ram", "ram_bytes"), ("vram", "single_gpu_bytes"),
                           ("working_volume", "working_volume_bytes"))
    }
    return dict(type="hardware_phase", version=1, check="DECLARED_BUDGET_AND_OBSERVATIONS_ONLY",
                phase=phase, profile_source=target["profile_source"], instances=instances,
                required=required, recording=summary, free_capacity_counts=margins,
                topology_check="UNOBSERVED",
                interpretation_notice=(
                    "Operator labels only. Compares available bytes to the whole budget at each "
                    "sample, even during workload. NVIDIA index 0 only. CPU busy cannot establish "
                    "core counts. No machine identity, execution, allocation or causation inferred."
                ), **_FLAGS)
