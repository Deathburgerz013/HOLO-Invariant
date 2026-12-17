"""Offline, descriptive returns to an operator-defined baseline band."""

from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from hashlib import sha256
import json

from holosim.hardware_correlation import PHASES
from holosim.hardware_recording import _METRICS, inspect_recording
from holosim.hardware_requirements import _FLAGS, _check, _integer, _unique

MAX_BODY = 256 * 1024
_GAP = 15


def _percent(row, key):
    value = row[key]
    if key.endswith("_percent"):
        return None if value is None else Fraction(str(value))
    free = value["available_percent"]
    if free is None:
        return None
    free = Fraction(str(free))
    return free if key == "working_volume" else 100 - free


def _mean(values, minimum):
    known = [v for v in values if v is not None]
    return sum(known) / len(known) if len(known) >= minimum else None


def _number(value):
    return None if value is None else float(value)


def _metric(series, times, tolerance, streak, spike):
    recovery = series[2]
    center, busy, after = (_mean(values, streak) for values in series)
    start = None if center is None or busy is None else busy - center
    end = None if center is None or after is None else after - center
    direction = "UNKNOWN"
    if start is not None and end is not None:
        direction = ("CLOSER" if abs(end) < abs(start) else
                     "FARTHER" if abs(end) > abs(start) else "SAME_DISTANCE")

    first = None
    within = outside = longest = 0
    later_exit = False
    excursions = []
    for i, value in enumerate(recovery):
        if i and times[i] - times[i-1] > timedelta(seconds=_GAP):
            within = outside = 0
        if center is None or value is None:
            within = outside = 0
            continue
        delta = value - center
        if abs(delta) >= spike:
            excursions.append(dict(index=i, deviation_pp=float(delta)))
        if abs(delta) <= tolerance:
            within += 1
            outside = 0
            if within == streak and first is None:
                first = i
        else:
            later_exit |= first is not None
            outside += 1
            within = 0
            longest = max(longest, outside)

    status = "INCONCLUSIVE"
    if start is not None:
        if abs(start) <= tolerance:
            status = "WORKLOAD_MEAN_IN_BAND"
        elif first is not None:
            status = "RETURN_THEN_EXIT" if later_exit else "RETURN_OBSERVED"
        elif longest >= streak:
            status = "PERSISTENT_DEVIATION"

    confirmed = None
    if status in ("RETURN_OBSERVED", "RETURN_THEN_EXIT"):
        confirmed = dict(first_in_band_utc=times[first-streak+1].isoformat(),
                         confirmed_utc=times[first].isoformat(),
                         seconds_from_first_recovery_sample=(times[first]-times[0]).total_seconds())
    return dict(status=status, baseline_mean=_number(center), workload_delta_pp=_number(start),
                recovery_delta_pp=_number(end), mean_direction=direction, return_window=confirmed,
                longest_outside_run=longest, ending_inside_run=within,
                recovery_excursions=excursions,
                readings=[[_number(v) for v in values] for values in series])


def _settings(tolerance_pp, streak, spike_pp):
    _check(_integer(streak, 2) and streak <= 60, "streak")
    for value in (tolerance_pp, spike_pp):
        _check(type(value) in (int, float) and 0 <= value <= 100, "threshold")
    _check(tolerance_pp < spike_pp, "threshold order")


def _inputs(recordings):
    _check(type(recordings) is list and len(recordings) == 3, "recordings")
    sources, windows, previous = [], [], None
    for phase, text in zip(PHASES, recordings):
        info = inspect_recording(text)
        rows = json.loads(text)["samples"]
        stamps = [row["completed_utc"] for row in rows]
        _check(previous is None or previous < datetime.fromisoformat(stamps[0]), "period order")
        previous = datetime.fromisoformat(stamps[-1])
        breaks = [i for i in range(1, len(stamps))
                  if datetime.fromisoformat(stamps[i]) - datetime.fromisoformat(stamps[i-1])
                  > timedelta(seconds=_GAP)]
        sources.append(dict(phase=phase, file_sha256=info["file_sha256"], timestamps=stamps,
                            break_before=breaks))
        windows.append(rows)
    times = [datetime.fromisoformat(t) for t in sources[-1]["timestamps"]]
    series = {key: [[_percent(row, key) for row in rows] for rows in windows]
              for key in _METRICS}
    return sources, times, series


def analyze(recordings, tolerance_pp, streak, spike_pp):
    _settings(tolerance_pp, streak, spike_pp)
    sources, times, series = _inputs(recordings)
    tolerance, spike = Fraction(str(tolerance_pp)), Fraction(str(spike_pp))
    metrics = {key: _metric(values, times, tolerance, streak, spike)
               for key, values in series.items()}
    return dict(type="hardware_recovery", version=1, check="DESCRIPTIVE_ONLY", sources=sources,
                tolerance_pp=tolerance_pp, streak=streak, spike_pp=spike_pp, max_gap_seconds=_GAP,
                metrics=metrics, **_FLAGS,
                interpretation_notice="Operator labels. Equal-weight known samples. Time starts at "
                "first recovery sample. Excursions use zero-based recovery indices. No proof of "
                "machine identity, workload attribution, continuous recovery or hardware fault.")


def sensitivity(recordings, bands_pp, streaks, spike_pp):
    """Compare adjacent settings on a finite grid, without inferring a cause."""
    for axis in (bands_pp, streaks):
        _check(type(axis) is list and 2 <= len(axis) <= 5, "axis size")
    for band in bands_pp:
        for run in streaks:
            _settings(band, run, spike_pp)
    for axis in (bands_pp, streaks):
        _check(all(a < b for a, b in zip(axis, axis[1:])), "increasing axis")

    sources, times, series = _inputs(recordings)
    spike = Fraction(str(spike_pp))
    metrics = {}
    for key, values in series.items():
        rows, statuses = [], set()
        for i, run in enumerate(streaks):
            row = []
            for j, band in enumerate(bands_pp):
                result = _metric(values, times, Fraction(str(band)), run, spike)
                status = result["status"]
                statuses.add(status)
                changes = []
                if j and row[-1]["status"] != status:
                    changes.append("band")
                if i and rows[-1][j]["status"] != status:
                    changes.append("run")
                window = result["return_window"]
                row.append(dict(status=status, changes=changes,
                                confirmed_seconds=window["seconds_from_first_recovery_sample"]
                                if window else None,
                                longest_outside_run=result["longest_outside_run"],
                                excursion_count=len(result["recovery_excursions"])))
            rows.append(row)
        summary = "VARIES" if len(statuses) > 1 else "UNCHANGED"
        if statuses == {"INCONCLUSIVE"}:
            summary = "ALL_INCONCLUSIVE"
        metrics[key] = dict(summary=summary, rows=rows)
    return dict(type="hardware_recovery_sensitivity", version=1, check="DESCRIPTIVE_ONLY",
                sources=sources, bands_pp=bands_pp, streaks=streaks, spike_pp=spike_pp,
                max_gap_seconds=_GAP, metrics=metrics, **_FLAGS,
                interpretation_notice="Rows are run lengths, columns are bands. Changes compare "
                "status to the left (band) and above (run). Only these settings were checked. "
                "No proof of continuous recovery, workload execution, cause or optimal settings.")


def _same(expected, actual):
    # Browser exports can render 10.0 as 10. Booleans never count as numbers.
    if type(expected) in (int, float):
        return type(actual) in (int, Decimal) and Decimal(str(expected)) == actual
    if type(expected) is not type(actual):
        return False
    if isinstance(expected, dict):
        return expected.keys() == actual.keys() and all(
            _same(value, actual[key]) for key, value in expected.items())
    if isinstance(expected, list):
        return len(expected) == len(actual) and all(
            _same(a, b) for a, b in zip(expected, actual))
    return expected == actual


def _reject_constant(value):
    raise ValueError("non-finite number")


def replay(recordings, report):
    """Repeat the calculation under supplied settings. No origin or execution claim."""
    _check(type(report) is str and len(report.encode("utf-8")) <= 65536, "report size")
    try:
        saved = json.loads(report, object_pairs_hook=_unique, parse_float=Decimal,
                           parse_constant=_reject_constant)
    except InvalidOperation as exc:
        raise ValueError("invalid number") from exc
    _check(type(saved) is dict and saved.get("type") == "hardware_recovery"
           and type(saved.get("version")) is int and saved["version"] == 1, "report")
    settings = {}
    for key in ("tolerance_pp", "streak", "spike_pp"):
        value = saved.get(key)
        if type(value) is Decimal and key != "streak":
            _check(0 <= value <= 100 and Decimal(str(float(value))) == value, "precision")
            value = float(value)
        settings[key] = value
    fresh = analyze(recordings, **settings)
    differences = []
    if saved.keys() != fresh.keys():
        differences.append("report fields")
    for key, expected in fresh.items():
        actual = saved.get(key)
        if key == "metrics" and type(actual) is dict and expected.keys() == actual.keys():
            for name, metric in expected.items():
                other = actual[name]
                if type(other) is not dict or metric.keys() != other.keys():
                    differences.append(name + ".fields")
                else:
                    differences.extend(name + "." + field for field, value in metric.items()
                                       if not _same(value, other[field]))
        elif key == "sources" and type(actual) is list and len(actual) == 3:
            for source, other in zip(expected, actual):
                if type(other) is not dict or source.keys() != other.keys():
                    differences.append(source["phase"] + ".fields")
                else:
                    differences.extend(source["phase"] + "." + field
                                       for field, value in source.items()
                                       if not _same(value, other[field]))
        elif key not in saved or not _same(expected, actual):
            differences.append(key)
    return dict(type="hardware_recovery_replay", version=1, check="RECALCULATION_ONLY",
                status="MISMATCH" if differences else "MATCH", differences=differences,
                report_sha256=sha256(report.encode("utf-8")).hexdigest(),
                recording_sha256={s["phase"]: s["file_sha256"] for s in fresh["sources"]},
                settings=settings, **_FLAGS,
                interpretation_notice="Recomputed with report settings. A match cannot prove "
                "origin, original settings, workload execution or continuous recovery.")


def recovery_request(raw):
    _check(len(raw) <= MAX_BODY, "size")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if type(data) is dict and set(data) == {"recordings", "bands_pp", "streaks", "spike_pp"}:
        return sensitivity(**data)
    if type(data) is dict and set(data) == {"recordings", "report"}:
        return replay(**data)
    _check(type(data) is dict and set(data) == {"recordings", "tolerance_pp", "streak", "spike_pp"},
           "recovery request")
    return analyze(**data)
