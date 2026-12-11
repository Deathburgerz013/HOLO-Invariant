"""Preserve one pytest problem, an optional supplied correction, and one retry."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

MAX_ARTIFACT_BYTES = 4 * 1024 * 1024


def _read_artifact(path: Path) -> bytes:
    with path.open("rb") as artifact:
        data = artifact.read(MAX_ARTIFACT_BYTES + 1)
    if not data or len(data) > MAX_ARTIFACT_BYTES:
        raise ValueError(f"{path}: expected a nonempty artifact up to 4 MiB")
    return data


def _preserve(data: bytes) -> dict[str, str]:
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "base64": base64.b64encode(data).decode("ascii"),
    }


def _observe(report: bytes, label: str, selected: tuple[str, str] | None) -> dict:
    xml = report.decode("utf-8")
    if "<!DOCTYPE" in xml:
        raise ValueError(f"{label}: document types are unsupported")
    root = ET.fromstring(xml)
    if root.tag == "testsuites":
        cases = root.findall("./testsuite/testcase")
    elif root.tag == "testsuite":
        cases = root.findall("./testcase")
    else:
        cases = []
    if selected is not None:
        cases = [
            case for case in cases
            if (case.get("classname"), case.get("name")) == selected
        ]
        if not cases:
            raise ValueError(f"{label}: selected testcase was not found")
    identities = {(case.get("classname"), case.get("name")) for case in cases}
    if len(identities) != 1:
        raise ValueError(f"{label}: expected a pytest JUnit report with exactly one testcase identity")
    classname, name = identities.pop()
    if not classname or not name:
        raise ValueError(f"{label}: testcase identity is missing")
    findings = [
        {"kind": child.tag.upper(), "message": child.get("message"), "detail": child.text}
        for case in cases
        for child in case
        if child.tag in {"error", "failure", "skipped"}
    ]
    outcomes = {finding["kind"] for finding in findings}
    outcome = next(
        (kind for kind in ("ERROR", "FAILURE", "SKIPPED") if kind in outcomes), "PASSED"
    )
    return {
        "classname": classname,
        "name": name,
        "outcome": outcome,
        "findings": findings,
        "junit_xml": _preserve(report),
    }


def build_snapshot(
    before: Path,
    patch: Path | None,
    retry: Path,
    *,
    before_case: tuple[str, str] | None = None,
    retry_case: tuple[str, str] | None = None,
) -> dict:
    """Pair operator-supplied artifacts without asserting causality or authority."""
    original = _observe(_read_artifact(before), "before", before_case)
    rerun = _observe(_read_artifact(retry), "retry", retry_case)
    if original["outcome"] not in {"ERROR", "FAILURE"}:
        raise ValueError("before: expected an ERROR or FAILURE")
    notice = (
        "The reports show their recorded outcomes. The supplied files alone do not "
        "prove patch application, test equivalence, or root cause."
    )
    if patch is None:
        notice = (
            "No patch was supplied. The reports show their recorded outcomes and do not "
            "establish that the code or environment was unchanged or explain the outcome."
        )
    return {
        "type": "pytest_correction_snapshot",
        "version": 2 if patch is None else 1,
        "before": original,
        "correction_patch": None if patch is None else _preserve(_read_artifact(patch)),
        "retry": rerun,
        "association": "OPERATOR_SUPPLIED",
        "interpretation_notice": notice,
        "truth_claimed": False,
        "accepted": False,
        "execution_authority": "NONE",
        "write_authority": "NONE",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True, help="Original JUnit XML")
    correction = parser.add_mutually_exclusive_group(required=True)
    correction.add_argument("--patch", type=Path, help="Exact correction patch")
    correction.add_argument("--no-patch", action="store_true", help="Record a retry without a supplied patch")
    parser.add_argument("--retry", type=Path, required=True, help="Retry JUnit XML")
    for side in ("before", "retry"):
        parser.add_argument(
            f"--{side}-case", nargs=2, metavar=("CLASSNAME", "NAME"), type=str,
            help=f"Exact testcase attributes in the {side} report",
        )
    parser.add_argument("--output", type=Path, required=True, help="New snapshot JSON file")
    args = parser.parse_args()
    try:
        snapshot = build_snapshot(
            args.before, args.patch, args.retry,
            before_case=tuple(args.before_case) if args.before_case else None,
            retry_case=tuple(args.retry_case) if args.retry_case else None,
        )
        encoded = (json.dumps(snapshot, indent=2, sort_keys=True) + "\n").encode("utf-8")
        with args.output.open("xb") as output:
            output.write(encoded)
    except (OSError, ValueError, ET.ParseError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
