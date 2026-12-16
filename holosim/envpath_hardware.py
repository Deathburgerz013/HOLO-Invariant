"""Local EnvPath adapter. Browser inputs are JSON contents, never filesystem paths."""

import json
from threading import Lock

from holosim._hardware_report import SavedReport
from holosim.hardware_correlation import describe_phase
from holosim.hardware_inventory import _capacity, inventory
from holosim.hardware_mixed_workloads import calculate_mixed
from holosim.hardware_monitor import sample
from holosim.hardware_recording import encode, export_recording, inspect_recording
from holosim.hardware_requirements import (
    _FLAGS, _MIB, _check, _integer, _load, _unique, load_profile,
)
from holosim.hardware_target_requirements import _comparison

_CAPTURE = Lock()


def _snapshot(text):
    _check(type(text) is str, "file contents")
    return SavedReport(text.encode("utf-8"))


def _display(value):
    # Preserve exact integers across the browser's 53-bit precision boundary.
    if type(value) is int:
        return str(value)
    if isinstance(value, dict):
        return {k: _display(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_display(v) for v in value]
    return value


def _replacement(inv, required, changes):
    _check(type(changes) is dict and set(changes) <= {"ram", "working_volume", "single_gpu"},
           "replacements")
    if not changes:
        return None
    model = inv.copy()
    for key, mib in changes.items():
        _check(_integer(mib, 1) and _integer(mib * _MIB, 1)
               and required[key + "_bytes"] is not None, "replacement")
        capacity = _capacity(mib * _MIB, None)
        if key == "single_gpu":
            model["nvidia_smi"] = [dict(name="Replacement GPU", memory=capacity)]
        else:
            model[key] = capacity
    return dict(replacement_mib=changes, total=_comparison(model, required, "total"))


def hardware_request(raw):
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    _check(type(data) is dict, "request")
    action = data.pop("action", None)
    if action == "phase" and set(data) == {"phase", "profile", "instances", "recording"}:
        result = describe_phase(**data)
        return dict(view=_display(result), evidence=encode(result), **_FLAGS)
    if action == "recording_export" and set(data) == {"rows"}:
        return export_recording(data["rows"])
    if action == "recording_inspect" and set(data) == {"text"}:
        return inspect_recording(data["text"])
    if action in ("capture", "sample") and not data:
        _check(_CAPTURE.acquire(blocking=False), "capture already running")
        try:
            if action == "sample":
                reading = sample()
                # Keep original integer precision for the browser export.
                return dict(reading, sample_json=encode(reading))
            return dict(text=json.dumps(inventory(), allow_nan=False, indent=2), **_FLAGS)
        finally:
            _CAPTURE.release()
    if action == "profile" and set(data) == {"text"}:
        budget, identity = load_profile(_snapshot(data["text"]))
        return dict(budget=_display(budget), source=identity, **_FLAGS)
    _check(action == "plan" and set(data) == {"text", "rows", "changes"}, "action")
    snapshot = _snapshot(data["text"])
    inv, source = _load(snapshot)
    rows = data["rows"]
    _check(type(rows) is list and len(rows) <= 64, "rows")
    items = []
    for row in rows:
        _check(type(row) is dict and set(row) == {"text", "count"}, "row")
        items.append((_snapshot(row["text"]), row["count"]))
    # Validate memory shapes even when viewing inventory alone.
    if not items:
        _check(data["changes"] == {}, "changes without workloads")
        empty = dict.fromkeys(("physical_cores", "logical_processors", "ram_bytes",
                               "working_volume_bytes", "single_gpu_bytes"))
        _comparison(inv, empty, "total")
    report = calculate_mixed(items, snapshot) if items else None
    hypothetical = _replacement(inv, report["required"], data["changes"]) if items else None
    models = inv.get("cpu_models")
    _check(models is None or (type(models) is list and all(type(m) is str for m in models)),
           "CPU models")
    summary = dict(cpu_models=models, physical_cores=inv["physical_cores"],
                   logical_processors=inv["logical_processors"], ram=inv["ram"],
                   working_volume=inv["working_volume"],
                   devices=[dict(name=d["name"], memory=d["memory"]) for d in inv["nvidia_smi"] or []])
    result = dict(source=source, inventory=summary, report=report, hypothetical=hypothetical,
                  **_FLAGS)
    return dict(view=_display(result), evidence=json.dumps(result, indent=2, allow_nan=False),
                **_FLAGS)
