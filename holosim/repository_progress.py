"""Commit-bound development observations, not a progress score or approval."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import platform
import sys
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from holosim.pytest_collection_ci_gate import CollectionGateError, compare_revisions
from holosim.pytest_correction_snapshot import ArtifactSizeError, _cases, _read_artifact

MAX_PATHS = 10000
MAX_TREE_BYTES = 8 * 1024 * 1024
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
AUTHORITY = {"accepted": False, "truth_claimed": False,
             "write_authority": "NONE", "execution_authority": "NONE"}


class ProgressError(ValueError):
    pass


def _git(repo, *args):
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                            timeout=120, check=False)
    if result.returncode:
        raise ProgressError("Git observation failed: " + args[0])
    return result.stdout


def _commit(repo, value):
    if not re.fullmatch(r"[0-9a-f]{7,64}", value):
        raise ProgressError("Expected a Git commit hash.")
    result = _git(repo, "rev-parse", "--verify", value + "^{commit}").decode("ascii").strip()
    if not SHA.fullmatch(result):
        raise ProgressError("Invalid resolved commit hash.")
    return result


def _tree(repo, commit):
    raw = _git(repo, "ls-tree", "--full-tree", "-r", "-z", commit)
    if len(raw) > MAX_TREE_BYTES:
        raise ProgressError("Tree exceeds observation byte limit.")
    result = {}
    for row in raw.split(b"\0")[:-1]:
        meta, path = row.split(b"\t", 1)
        mode, kind, oid = meta.decode("ascii").split(" ")
        name = path.decode("utf-8", errors="strict")
        if not name or name in result or not SHA.fullmatch(oid):
            raise ProgressError("Malformed tree identity.")
        result[name] = {"mode": mode, "kind": kind, "object_id": oid}
        if len(result) > MAX_PATHS:
            raise ProgressError("Tree exceeds observation path limit.")
    return result


def _surface(path):
    if path.startswith("tests/") or path.startswith("test_"):
        return "tests"
    if path.startswith(".github/workflows/"):
        return "workflows"
    if path.startswith("docs/") or path in {"README.md", "AGENTS.md"}:
        return "documentation"
    if path.startswith("schemas/"):
        return "schemas"
    if path.startswith(("holosim/", "core/")):
        return "implementation"
    return "other"


def _tree_delta(repo, base, head):
    before, after = _tree(repo, base), _tree(repo, head)
    changes = []
    for path in sorted(before.keys() | after.keys()):
        old, new = before.get(path), after.get(path)
        if old != new:
            changes.append({"path": path, "surface": _surface(path),
                            "change": "ADDED" if old is None else "REMOVED" if new is None else "MODIFIED",
                            "before": old, "after": new})
    counts = {kind: {change: 0 for change in ("ADDED", "REMOVED", "MODIFIED")}
              for kind in ("tests", "workflows", "documentation", "schemas", "implementation", "other")}
    for change in changes:
        counts[change["surface"]][change["change"]] += 1
    return {"status": "OBSERVED", "base_paths": len(before), "head_paths": len(after),
            "counts": counts, "changes": changes}


def _collection(repo, base, head):
    # Run committed candidate code in a disposable detached worktree. The
    # existing gate isolates both revisions' package imports and compares IDs.
    with tempfile.TemporaryDirectory(prefix="holo-progress-") as temp:
        checkout = Path(temp) / "head"
        _git(repo, "worktree", "add", "--detach", str(checkout), head)
        try:
            return compare_revisions(checkout, base)
        finally:
            _git(repo, "worktree", "remove", "--force", str(checkout))


def _is_collection_skip_marker(case):
    """Recognize the reported marker, not a collected testcase identity."""
    return (case.get("classname") == ""
            and bool(case.get("name", "").strip())
            and len(case) == 1
            and case[0].tag == "skipped"
            and case[0].attrib == {"message": "collection skipped"}
            and len(case[0]) == 0)


def _runtime(junit, run_outcome):
    result = {"status": "NOT_SUPPLIED", "run_outcome": run_outcome,
              "association": "CALLER_SUPPLIED_NOT_AUTHENTICATED",
              "baseline_outcomes": "UNKNOWN"}
    if junit is None:
        return result
    def unavailable(reason):
        # Fixed diagnostic codes, never paths, XML contents or exception text.
        return {**result, "status": "UNAVAILABLE", "reason": reason}

    try:
        raw = _read_artifact(Path(junit))
    except ArtifactSizeError as exc:
        return unavailable(exc.reason)
    except FileNotFoundError:
        return unavailable("ARTIFACT_NOT_FOUND")
    except (OSError, ValueError):
        return unavailable("ARTIFACT_READ_FAILED")

    try:
        cases = _cases(raw, "progress")
    except UnicodeError:
        return unavailable("INVALID_UTF8")
    except ET.ParseError:
        return unavailable("INVALID_XML")
    except ValueError:
        return unavailable("UNSUPPORTED_XML")
    if not cases:
        return unavailable("NO_TESTCASE_ROWS")
    if len(cases) > MAX_PATHS * 2:
        return unavailable("TESTCASE_ROW_LIMIT")

    counts = dict.fromkeys(("no_failure_error_or_skip", "failure", "error",
                            "skipped", "xfail_marker", "collection_skip_marker"), 0)
    for case in cases:
        if _is_collection_skip_marker(case):
            # This row is not a fully identified testcase. Do not infer
            # collection provenance, identity, or the number of skipped tests.
            counts["collection_skip_marker"] += 1
            continue
        if not case.get("classname") or not case.get("name"):
            return unavailable("MISSING_TESTCASE_IDENTITY")
        # Counts are XML testcase rows, not unique pytest identities.
        # Prefer errors, then failures, then skipped/xfail.
        if case.find("error") is not None:
            counts["error"] += 1
        elif case.find("failure") is not None:
            counts["failure"] += 1
        elif (skip := case.find("skipped")) is not None:
            counts["xfail_marker" if skip.get("type") == "pytest.xfail" else "skipped"] += 1
        else:
            counts["no_failure_error_or_skip"] += 1
    return {**result, "status": "RECORDED_ROWS", "junit_sha256": hashlib.sha256(raw).hexdigest(),
            "junit_bytes": len(raw), "row_count": len(cases), "counts": counts}


def observe(repo, *, base_sha=None, head_sha=None, collect=False, junit=None,
            run_outcome="unknown"):
    """Observe named commits; never equate file/test growth with improvement."""
    repo = Path(repo).resolve()
    head = _commit(repo, _git(repo, "rev-parse", "HEAD").decode("ascii").strip()
                   if head_sha is None else head_sha)
    report = {"type": "repository_progress_observation", "version": 1,
              "head_commit": head, "base_commit": None, "baseline_request": base_sha,
              "comparison_scope": "ENDPOINTS_ONLY",
              "observer_environment": {"python": sys.version.split()[0],
                                       "platform": platform.system(), "machine": platform.machine()},
              "tree": {"status": "UNKNOWN"}, "collection": {"status": "NOT_REQUESTED"},
              "runtime": _runtime(junit, run_outcome),
              "capability_change": "NOT_EVALUATED", "semantic_progress": "NOT_EVALUATED",
              "interpretation_notice": "File identity and test collection changes are not proof of "
              "functionality, test equivalence, correction, or improvement. Runtime rows are supplied "
              "observations, not a baseline comparison or a proof of completeness.", **AUTHORITY}
    try:
        if base_sha is None:
            parents = _git(repo, "rev-list", "--parents", "-n", "1", head).decode("ascii").split()
            if len(parents) < 2:
                raise ProgressError("No first parent.")
            base_sha = parents[1]
        base = _commit(repo, base_sha)
        report["base_commit"] = base
        _git(repo, "merge-base", "--is-ancestor", base, head)
        report["ancestry"] = "ANCESTOR_OR_IDENTICAL"
        report["tree"] = _tree_delta(repo, base, head)
    except (ProgressError, OSError, ValueError, subprocess.TimeoutExpired):
        report.setdefault("ancestry", "UNKNOWN_OR_NON_ANCESTOR")
        if collect:
            report["collection"] = {"status": "UNAVAILABLE", "reason": "BASELINE_OR_TREE_UNAVAILABLE"}
    else:
        if collect:
            try:
                report["collection"] = _collection(repo, base, head)
            except (CollectionGateError, ProgressError, OSError, ValueError, subprocess.TimeoutExpired):
                report["collection"] = {"status": "UNAVAILABLE", "reason": "COLLECTION_FAILED"}
    encoded = json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                         allow_nan=False).encode("utf-8")
    return {**report, "receipt_sha256": hashlib.sha256(encoded).hexdigest()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", default=".")
    parser.add_argument("--base-sha", help="Default: first parent of head")
    parser.add_argument("--head-sha", help="Default: current Git HEAD")
    parser.add_argument("--collect", action="store_true", help="Execute isolated collection on both commits")
    parser.add_argument("--require-preserved", action="store_true", help="Fail on missing identities or unavailable collection")
    parser.add_argument("--junit", type=Path, help="Optional separately supplied current run JUnit XML")
    parser.add_argument("--run-outcome", choices=("success", "failure", "cancelled", "skipped", "unknown"), default="unknown")
    parser.add_argument("--output", type=Path, help="Create a new JSON file instead of stdout")
    args = parser.parse_args(argv)
    if args.require_preserved and not args.collect:
        parser.error("--require-preserved requires --collect")
    try:
        report = observe(args.repository, base_sha=args.base_sha, head_sha=args.head_sha,
                         collect=args.collect, junit=args.junit, run_outcome=args.run_outcome)
        data = json.dumps(report, indent=2, ensure_ascii=True, allow_nan=False) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(data)
            print("- Base:", report["base_commit"] or "UNKNOWN")
            print("- Head:", report["head_commit"])
            print("- Tree:", report["tree"]["status"])
            if "counts" in report["tree"]:
                for name, counts in report["tree"]["counts"].items():
                    print(f"- {name}: +{counts['ADDED']} / -{counts['REMOVED']} / changed {counts['MODIFIED']}")
            print("- Collection:", report["collection"]["status"])
            if "added" in report["collection"]:
                print("- Added test identities:", len(report["collection"]["added"]))
                print("- Missing test identities:", len(report["collection"]["missing"]))
                print("- Collected tests:", report["collection"]["previous_count"], "→",
                      report["collection"]["current_count"])
            print("- Runtime:", report["runtime"]["status"], "| run outcome:", report["runtime"]["run_outcome"])
            if "reason" in report["runtime"]:
                print("  - Runtime reason:", report["runtime"]["reason"])
            for name, count in report["runtime"].get("counts", {}).items():
                print(f"  - JUnit {name}: {count}")
            print("- Semantic progress: NOT_EVALUATED; baseline run outcomes: UNKNOWN")
        else:
            print(data, end="")
    except (ProgressError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print("PROGRESS_OBSERVATION_ERROR:", exc)
        return 2
    if args.require_preserved:
        status = report["collection"]["status"]
        if status == "LOSS_DETECTED":
            return 1
        if status != "PRESERVED":
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
