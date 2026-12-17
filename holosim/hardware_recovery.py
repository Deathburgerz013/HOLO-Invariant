"""Offline, descriptive returns to an operator-defined baseline band."""

from datetime import datetime, timedelta
from fractions import Fraction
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


def analyze(recordings, tolerance_pp, streak, spike_pp):
    _check(type(recordings) is list and len(recordings) == 3, "recordings")
    _check(_integer(streak, 2) and streak <= 60, "streak")
    for value in (tolerance_pp, spike_pp):
        _check(type(value) in (int, float) and 0 <= value <= 100, "threshold")
    _check(tolerance_pp < spike_pp, "threshold order")
    tolerance, spike = Fraction(str(tolerance_pp)), Fraction(str(spike_pp))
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
    metrics = {}
    for key in _METRICS:
        series = [[_percent(row, key) for row in rows] for rows in windows]
        metrics[key] = _metric(series, times, tolerance, streak, spike)
    return dict(type="hardware_recovery", version=1, check="DESCRIPTIVE_ONLY", sources=sources,
                tolerance_pp=tolerance_pp, streak=streak, spike_pp=spike_pp, max_gap_seconds=_GAP,
                metrics=metrics, **_FLAGS,
                interpretation_notice="Operator labels. Equal-weight known samples. Time starts at "
                "first recovery sample. Excursions use zero-based recovery indices. No proof of "
                "machine identity, workload attribution, continuous recovery or hardware fault.")


def recovery_request(raw):
    _check(len(raw) <= MAX_BODY, "size")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    _check(type(data) is dict and set(data) == {"recordings", "tolerance_pp", "streak", "spike_pp"},
           "recovery request")
    return analyze(**data)
