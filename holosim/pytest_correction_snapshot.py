"""Preserve one pytest problem, an optional supplied correction, and one retry."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024
MAX_ARTIFACT_BYTES = 4 * 1024 * 1024


class ArtifactSizeError(ValueError):
    """Distinguish size rejection without changing the shared reader's limit."""

    def __init__(self, path: Path, reason: str):
        super().__init__(f"{path}: expected a nonempty artifact up to 4 MiB")
        self.reason = reason


def _read_artifact(path: Path) -> bytes:
    with path.open("rb") as artifact:
        data = artifact.read(MAX_ARTIFACT_BYTES + 1)
    if not data:
        raise ArtifactSizeError(path, "EMPTY_ARTIFACT")
    if len(data) > MAX_ARTIFACT_BYTES:
        raise ArtifactSizeError(path, "ARTIFACT_TOO_LARGE")
    return data


def _preserve(data: bytes) -> dict[str, str]:
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "base64": base64.b64encode(data).decode("ascii"),
    }


def _cases(report: bytes, label: str) -> list[ET.Element]:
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
    return cases


def _observe(report: bytes, label: str, selected: tuple[str, str] | None) -> dict:
    cases = _cases(report, label)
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
    return {**_summary(classname, name, cases), "junit_xml": _preserve(report)}


def _summary(classname: str, name: str, cases: list[ET.Element]) -> dict:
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
    return _assemble(original, None if patch is None else _read_artifact(patch), rerun)


def _assemble(original: dict, patch: bytes | None, rerun: dict) -> dict:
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
        "correction_patch": None if patch is None else _preserve(patch),
        "retry": rerun,
        "association": "OPERATOR_SUPPLIED",
        "interpretation_notice": notice,
        "truth_claimed": False,
        "accepted": False,
        "execution_authority": "NONE",
        "write_authority": "NONE",
    }


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _decode(artifact, label: str) -> bytes:
    if not isinstance(artifact, dict) or not isinstance(artifact.get("base64"), str):
        raise ValueError(f"{label}: missing encoded artifact")
    encoded = artifact["base64"]
    if not encoded or len(encoded) > 4 * ((MAX_ARTIFACT_BYTES + 2) // 3):
        raise ValueError(f"{label}: invalid artifact size")
    data = base64.b64decode(encoded, validate=True)
    if not data or len(data) > MAX_ARTIFACT_BYTES or _preserve(data) != artifact:
        raise ValueError(f"{label}: artifact size, encoding or SHA-256 mismatch")
    return data


def verify_snapshot(path: Path) -> dict:
    """Check internal consistency only. No external provenance is inferred."""
    status, _ = _load_verified(path)
    return status


def _load_verified(path: Path) -> tuple[dict, dict]:
    """Bind the status and parsed evidence to the same bounded read."""
    with path.open("rb") as source:
        raw = source.read(MAX_SNAPSHOT_BYTES + 1)
    if len(raw) > MAX_SNAPSHOT_BYTES:
        raise ValueError("snapshot exceeds 64 MiB")
    snapshot = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys)
    if not isinstance(snapshot, dict) or type(snapshot.get("version")) is not int:
        raise ValueError("invalid snapshot version")
    version = snapshot["version"]
    patch = snapshot.get("correction_patch")
    if version == 1:
        patch = _decode(patch, "correction_patch")
    elif version != 2 or patch is not None:
        raise ValueError("unsupported version or patch mode")

    reports = {}
    for side in ("before", "retry"):
        case = snapshot.get(side)
        if not isinstance(case, dict):
            raise ValueError(f"{side}: missing report")
        report = _decode(case.get("junit_xml"), side)
        identity = (case.get("classname"), case.get("name"))
        reports[side] = _observe(report, side, identity)
        if reports[side] != case:
            raise ValueError(f"{side}: summary differs from embedded JUnit XML")
    if reports["before"]["outcome"] not in {"ERROR", "FAILURE"}:
        raise ValueError("before: expected an ERROR or FAILURE")
    # JSON integers compare equal to Python booleans, so check flags by identity.
    if snapshot.get("accepted") is not False or snapshot.get("truth_claimed") is not False:
        raise ValueError("invalid snapshot flags")
    if snapshot != _assemble(reports["before"], patch, reports["retry"]):
        raise ValueError("snapshot metadata mismatch")
    return {
        "check": "INTERNAL_CONSISTENCY_ONLY",
        "snapshot_sha256": hashlib.sha256(raw).hexdigest(),
        "version": version,
        "before": reports["before"]["outcome"],
        "retry": reports["retry"]["outcome"],
        "truth_claimed": False,
        "accepted": False,
        "execution_authority": "NONE",
        "write_authority": "NONE",
    }, snapshot


def _has_diagnostic(findings: list[dict]) -> bool:
    return any(
        finding["kind"] in ("ERROR", "FAILURE")
        and any((finding[field] or "").strip() for field in ("message", "detail"))
        for finding in findings
    )


def build_history(paths: list[Path]) -> dict:
    """Group exact recorded diagnostics, without inferring chronology or cause."""
    if not paths:
        raise ValueError("expected at least one snapshot")
    groups = {}
    seen = set()
    for path in paths:
        status, snapshot = _load_verified(path)
        digest = status["snapshot_sha256"]
        if digest in seen:
            continue
        seen.add(digest)
        before = snapshot["before"]
        retry = snapshot["retry"]
        patch = snapshot["correction_patch"]
        # Ordered findings include kind, message and detail, including nulls.
        findings = json.dumps(before["findings"], sort_keys=True, separators=(",", ":"))
        key = (before["classname"], before["name"], findings)
        records = groups.setdefault(key, [])
        records.append({
            "snapshot_sha256": digest,
            "version": status["version"],
            "before_xml_sha256": before["junit_xml"]["sha256"],
            "patch_sha256": None if patch is None else patch["sha256"],
            "retry_xml_sha256": retry["junit_xml"]["sha256"],
            "retry_classname": retry["classname"],
            "retry_name": retry["name"],
            "retry_outcome": retry["outcome"],
        })
        del snapshot, before, retry, patch

    summaries = []
    for (classname, name, encoded), records in sorted(groups.items()):
        findings = json.loads(encoded)
        count = len({record["before_xml_sha256"] for record in records})
        summaries.append({
            "classname": classname,
            "name": name,
            "findings": findings,
            "distinct_before_reports": count,
            "repeated_diagnostic": count > 1 and _has_diagnostic(findings),
            "records": sorted(records, key=lambda record: record["snapshot_sha256"]),
        })
    return {
        "type": "pytest_correction_history",
        "version": 1,
        "check": "INTERNAL_CONSISTENCY_ONLY",
        "interpretation_notice": (
            "Distinct original XML hashes do not establish independent runs, "
            "chronology, test equivalence, patch application or root cause."
        ),
        "unique_snapshots": len(seen),
        "groups": summaries,
        "truth_claimed": False,
        "accepted": False,
        "execution_authority": "NONE",
        "write_authority": "NONE",
    }


def lookup_diagnostic(
    report: Path, paths: list[Path], *, case: tuple[str, str] | None = None,
) -> dict:
    """Compare a current JUnit finding with verified original observations."""
    current = _observe(_read_artifact(report), "lookup", case)
    if not _has_diagnostic(current["findings"]):
        raise ValueError("lookup: expected a nonblank ERROR or FAILURE diagnostic")
    digest = current.pop("junit_xml")["sha256"]
    current["xml_sha256"] = digest
    return _compare(current, build_history(paths))


def _compare(current: dict, history: dict) -> dict:
    digest = current["xml_sha256"]
    matches = []
    same_report = []
    for group in history["groups"]:
        if not all(group[field] == current[field] for field in ("classname", "name", "findings")):
            continue
        for record in group["records"]:
            if record["before_xml_sha256"] == digest:
                same_report.append(record["snapshot_sha256"])
            else:
                matches.append(record)
    return {
        "type": "pytest_diagnostic_lookup",
        "version": 1,
        "check": history["check"],
        "current": current,
        "unique_snapshots_checked": history["unique_snapshots"],
        "same_report_snapshot_sha256": same_report,
        "distinct_matching_reports": len({r["before_xml_sha256"] for r in matches}),
        "matches": matches,
        "interpretation_notice": history["interpretation_notice"] + (
            " Matches compare original findings only. A null patch hash means "
            "no patch was supplied. A passing retry does not prove a fix."
        ),
        "truth_claimed": False,
        "accepted": False,
        "execution_authority": "NONE",
        "write_authority": "NONE",
    }


def main() -> None:
    if any(arg.split("=", 1)[0] == "--lookup" for arg in sys.argv[1:]):
        lookup = argparse.ArgumentParser(description="Find exact diagnostic matches", allow_abbrev=False)
        lookup.add_argument("--lookup", type=Path, required=True, metavar="JUNIT_XML")
        lookup.add_argument("--case", nargs=2, metavar=("CLASSNAME", "NAME"))
        lookup.add_argument("--history", type=Path, nargs="+", action="extend", required=True)
        args = lookup.parse_args()
        try:
            result = lookup_diagnostic(
                args.lookup, args.history, case=tuple(args.case) if args.case else None,
            )
            print(json.dumps(result, sort_keys=True))
        except (OSError, ValueError, ET.ParseError, RecursionError) as error:
            lookup.exit(1, f"{lookup.prog}: {error}\n")
        return
    if any(arg.split("=", 1)[0] == "--history" for arg in sys.argv[1:]):
        history = argparse.ArgumentParser(description="Compare saved snapshots", allow_abbrev=False)
        history.add_argument("--history", type=Path, nargs="+", action="extend", required=True)
        paths = history.parse_args().history
        try:
            print(json.dumps(build_history(paths), sort_keys=True))
        except (OSError, ValueError, ET.ParseError, RecursionError) as error:
            history.exit(1, f"{history.prog}: {error}\n")
        return
    if "--verify" in sys.argv[1:] or any(arg.startswith("--verify=") for arg in sys.argv[1:]):
        check = argparse.ArgumentParser(description="Check snapshot consistency", allow_abbrev=False)
        check.add_argument("--verify", type=Path, required=True)
        path = check.parse_args().verify
        try:
            print(json.dumps(verify_snapshot(path), sort_keys=True))
        except (OSError, ValueError, ET.ParseError, RecursionError) as error:
            check.exit(1, f"{check.prog}: {error}\n")
        return
    parser = argparse.ArgumentParser(description=__doc__, epilog="Use --verify SNAPSHOT or [--lookup XML [--case CLASSNAME NAME]] --history SNAPSHOT ...")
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
