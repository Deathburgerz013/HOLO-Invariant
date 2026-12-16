"""Bounded EnvPath recording files. Checksums detect edits, not authorship."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import statistics

from holosim.hardware_requirements import _FLAGS, _check, _envelope, _memory, _unique

_KIND = "hardware_recording"
_SCOPE = "INTERNAL_CONSISTENCY_ONLY"
_METRICS = ("cpu_percent", "gpu_percent", "ram", "vram", "working_volume")
_SAMPLE_KEYS = {"type", "version", "check", "completed_utc", "gpu_index", *_FLAGS, *_METRICS}


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _parse(text):
    _check(type(text) is str and len(text.encode()) <= 65536, "recording size")
    return json.loads(text, object_pairs_hook=_unique)


def _summary(values):
    known = [n for n in values if n is not None]
    return dict(known=len(known), unknown=len(values)-len(known),
                minimum=min(known, default=None), maximum=max(known, default=None),
                mean=statistics.mean(known) if known else None,
                population_sd=statistics.pstdev(known) if known else None)


def _validate(samples):
    _check(type(samples) is list and 1 <= len(samples) <= 60, "sample count")
    series = {key: [] for key in _METRICS}
    previous = None
    for row in samples:
        _envelope(row, "hardware_sample")
        _check(set(row) == _SAMPLE_KEYS and row["check"] == "OBSERVATION_ONLY"
               and type(row["gpu_index"]) is int and row["gpu_index"] == 0, "sample")
        stamp = row["completed_utc"]
        _check(type(stamp) is str and stamp.endswith("+00:00"), "UTC")
        when = datetime.fromisoformat(stamp)
        _check(when.tzinfo == timezone.utc and when.isoformat() == stamp
               and (previous is None or when > previous), "timestamp order")
        previous = when
        for key in _METRICS:
            value = row[key]
            if key.endswith("_percent"):
                _check(value is None or (type(value) in (int, float) and 0 <= value <= 100),
                       "utilization")
            else:
                _memory(None, value)
                value = value["available_percent"]
                if value is not None and key != "working_volume":
                    value = round(100-value, 2)
            series[key].append(value)
    return {k: _summary(v) for k, v in series.items()}


def _pack(samples):
    payload = dict(type=_KIND, version=1, check=_SCOPE, samples=samples, **_FLAGS)
    digest = sha256(encode(payload).encode()).hexdigest()
    return encode(dict(payload, payload_sha256=digest)) + "\n"


def export_recording(rows):
    _check(type(rows) is list and 1 <= len(rows) <= 60, "sample count")
    samples = [_parse(text) for text in rows]
    _validate(samples)
    return dict(text=_pack(samples), check=_SCOPE, **_FLAGS)


def inspect_recording(text):
    obj = _parse(text)
    _envelope(obj, _KIND)
    samples = obj.get("samples")
    stats = _validate(samples)
    # Require the entire emitted format, including scope, digest and final LF.
    _check(_pack(samples) == text, "recording bytes")
    return dict(file_sha256=sha256(text.encode()).hexdigest(), count=len(samples),
                first=samples[0]["completed_utc"], last=samples[-1]["completed_utc"],
                stats=stats, check=_SCOPE, **_FLAGS)
