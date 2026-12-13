"""Opt-in pytest plugin for post-run comparison with supplied snapshots."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import pytest

from . import pytest_correction_snapshot as snapshots


def diagnose(report: Path, paths: list[Path]) -> dict:
    """Read one report and verify all supplied history before emitting any result."""
    raw = snapshots._read_artifact(report)
    digest = hashlib.sha256(raw).hexdigest()
    cases = snapshots._cases(raw, "suite")
    if not cases:
        raise ValueError("suite: no supported JUnit testcases")
    grouped = {}
    for case in cases:
        key = (case.get("classname", ""), case.get("name", ""))
        grouped.setdefault(key, []).append(case)
    history = snapshots.build_history(paths) if paths else None
    problems = []
    for (classname, name), elements in grouped.items():
        current = snapshots._summary(classname, name, elements)
        if current["outcome"] not in {"ERROR", "FAILURE"}:
            continue
        current["xml_sha256"] = digest
        if not classname or not name:
            reason = "MISSING_IDENTITY"
        elif not snapshots._has_diagnostic(current["findings"]):
            reason = "BLANK_DIAGNOSTIC"
        elif history is None:
            reason = "NO_HISTORY_SUPPLIED"
        else:
            problems.append({"status": "COMPARED", **snapshots._compare(current, history)})
            continue
        problems.append({"status": reason, "current": current})
    return {
        "type": "pytest_suite_diagnostics",
        "version": 1,
        "junit_xml": snapshots._preserve(raw),
        "unique_snapshots_checked": history["unique_snapshots"] if history else 0,
        "problems": problems,
        "interpretation_notice": "Recorded outcomes only. Root cause and patch effects are unresolved.",
        "accepted": False,
        "truth_claimed": False,
        "execution_authority": "NONE",
        "write_authority": "NONE",
    }


def pytest_addoption(parser):
    parser.addoption("--holo-history", action="append", default=[], metavar="SNAPSHOT",
                     help="Verified history input for automatic diagnostics (repeatable)")


_REPORT = pytest.StashKey[Path]()


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    if hasattr(config, "workerinput"):
        return
    xml = getattr(config.option, "xmlpath", None)
    if not xml:
        raise pytest.UsageError("HOLO diagnostics requires --junitxml with a new report path")
    report = Path(os.path.abspath(os.path.expanduser(os.path.expandvars(xml))))
    if os.path.lexists(report):
        raise pytest.UsageError("HOLO diagnostics refuses to overwrite an existing JUnit report")
    config.stash[_REPORT] = report


def _display(result: dict, output: Path) -> None:
    print(f"HOLO diagnostics: {output} (cause unresolved)", file=sys.stderr)
    for problem in result["problems"]:
        case = problem["current"]
        identity = json.dumps([case["classname"], case["name"]])
        print(f"  {identity} {case['outcome']} {problem['status']}", file=sys.stderr)
        if problem["status"] == "COMPARED":
            print(f"    distinct matching reports: {problem['distinct_matching_reports']}", file=sys.stderr)
        for match in problem.get("matches", []):
            patch = match["patch_sha256"] or "none supplied"
            retry = json.dumps([match["retry_classname"], match["retry_name"]])
            print(f"    snapshot={match['snapshot_sha256']} patch={patch} "
                  f"retry={match['retry_outcome']} {retry}", file=sys.stderr)


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_sessionfinish(session, exitstatus):
    # Let pytest finish writing JUnit before reading it. Never replace pytest's exit status.
    result = yield
    config = session.config
    if exitstatus and _REPORT in config.stash:
        report = config.stash[_REPORT]
        output = report.with_name(report.name + ".diagnostics.json")
        try:
            paths = [config.invocation_params.dir / path for path in config.getoption("holo_history")]
            diagnostics = diagnose(report, paths)
            if not diagnostics["problems"]:
                raise ValueError("no JUnit failure or error available for this exit")
            data = (json.dumps(diagnostics, sort_keys=True) + "\n").encode("ascii")
            with output.open("xb") as stream:
                stream.write(data)
            _display(diagnostics, output)
        except (OSError, ValueError, ET.ParseError, RecursionError) as error:
            print(f"HOLO diagnostics unavailable for {report}: {error}", file=sys.stderr)
    return result
