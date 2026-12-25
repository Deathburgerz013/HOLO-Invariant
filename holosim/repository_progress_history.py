"""Explicitly preserve progress receipts and inspect bounded first-parent coverage."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

from holosim.repository_progress import AUTHORITY, SHA, ProgressError, _commit, _git


MAX_RECEIPT_BYTES = 16 * 1024 * 1024
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
MAX_RECEIPTS = 1024
MAX_EDGES = 1024
DIGEST = re.compile(r"[0-9a-f]{64}")
REASON = re.compile(r"[A-Z_]{1,128}")
NOTICE = ("Hashes identify supplied bytes and internally bound fields, not their origin or truth. "
          "Exact endpoint receipts are not proof of test equivalence, successful execution, "
          "semantic progress or complete repository history. Distinct reports remain distinct.")


class HistoryError(ValueError):
    pass


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise HistoryError("Duplicate JSON field.")
        result[key] = value
    return result


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _is_sha(value, pattern=SHA):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _plain_path(path, mode):
    info = path.lstat()
    if not mode(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(
            stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
        raise HistoryError("Expected a regular file or directory, not a link/reparse point.")
    return info


def _read(path, limit=None):
    if limit is None:
        limit = MAX_RECEIPT_BYTES
    _plain_path(path, stat.S_ISREG)
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit:
        raise HistoryError("Receipt exceeds read bound or is empty.")
    return raw


def _status(report, key, allowed):
    value = report.get(key)
    if not isinstance(value, dict) or value.get("status") not in allowed:
        raise HistoryError("Invalid observation status: " + key)
    return value


def _reason(value):
    reason = value.get("reason")
    if reason is not None and (not isinstance(reason, str) or not REASON.fullmatch(reason)):
        raise HistoryError("Invalid rejection reason.")
    return reason


def _summary(raw):
    """Check v1 identity and projected fields; do not replay receipt observations."""
    try:
        report = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys)
        if not isinstance(report, dict) or report.get("type") != "repository_progress_observation" \
                or type(report.get("version")) is not int or report["version"] != 1:
            raise HistoryError("Expected a version 1 repository progress observation.")
        declared = report.pop("receipt_sha256", None)
        if not _is_sha(declared, DIGEST) or _digest(_canonical(report)) != declared:
            raise HistoryError("Canonical receipt hash mismatch.")
    except (UnicodeError, RecursionError, TypeError, ValueError) as exc:
        if isinstance(exc, HistoryError):
            raise
        raise HistoryError("Invalid bounded receipt JSON.") from exc

    if (report.get("accepted") is not False or report.get("truth_claimed") is not False
            or report.get("write_authority") != "NONE" or report.get("execution_authority") != "NONE"
            or report.get("semantic_progress") != "NOT_EVALUATED"
            or report.get("capability_change") != "NOT_EVALUATED"
            or report.get("comparison_scope") != "ENDPOINTS_ONLY"):
        raise HistoryError("Receipt authority or interpretation boundary mismatch.")
    head, base = report.get("head_commit"), report.get("base_commit")
    if not _is_sha(head) or "base_commit" not in report or (base is not None and not _is_sha(base)):
        raise HistoryError("Invalid endpoint identity.")
    tree = _status(report, "tree", ("OBSERVED", "UNKNOWN"))
    collection = _status(report, "collection", ("PRESERVED", "LOSS_DETECTED", "UNAVAILABLE", "NOT_REQUESTED"))
    runtime = _status(report, "runtime", ("RECORDED_ROWS", "UNAVAILABLE", "NOT_SUPPLIED"))
    outcome = runtime.get("run_outcome")
    if outcome not in ("success", "failure", "cancelled", "skipped", "unknown"):
        raise HistoryError("Invalid reported run outcome.")
    if runtime.get("association") != "CALLER_SUPPLIED_NOT_AUTHENTICATED" \
            or runtime.get("baseline_outcomes") != "UNKNOWN":
        raise HistoryError("Invalid runtime association.")
    environment = report.get("observer_environment")
    if not isinstance(environment, dict) or any(
            not isinstance(environment.get(k), str) or len(environment[k]) > 128
            for k in ("python", "platform", "machine")):
        raise HistoryError("Invalid observer environment.")
    summary = {
        "raw_sha256": _digest(raw), "receipt_sha256": declared, "bytes": len(raw),
        "base_commit": base, "head_commit": head,
        "reported_environment": {k: environment[k] for k in ("python", "platform", "machine")},
        "reported_tree_status": tree["status"], "reported_collection_status": collection["status"],
        "reported_collection_reason": _reason(collection), "reported_runtime_status": runtime["status"],
        "reported_runtime_reason": _reason(runtime), "reported_run_outcome": outcome,
    }
    if collection["status"] in ("PRESERVED", "LOSS_DETECTED"):
        added, missing = collection.get("added"), collection.get("missing")
        if not isinstance(added, list) or not isinstance(missing, list) or any(
                not isinstance(x, str) for x in added + missing):
            raise HistoryError("Invalid reported collection delta.")
        summary["reported_added_count"] = len(added)
        summary["reported_missing_count"] = len(missing)
    if runtime["status"] == "RECORDED_ROWS":
        counts = runtime.get("counts")
        required = {"no_failure_error_or_skip", "failure", "error", "skipped", "xfail_marker"}
        if (not isinstance(counts, dict) or set(counts) not in (required, required | {"collection_skip_marker"})
                or any(type(n) is not int or n < 0 for n in counts.values())
                or type(runtime.get("row_count")) is not int
                or not 0 < runtime["row_count"] <= 20000
                or sum(counts.values()) != runtime["row_count"]
                or not _is_sha(runtime.get("junit_sha256"), DIGEST)):
            raise HistoryError("Invalid reported runtime row summary.")
        summary["reported_runtime_counts"] = counts
        summary["reported_runtime_row_count"] = runtime["row_count"]
        summary["reported_junit_sha256"] = runtime["junit_sha256"]
    return summary


def _archive(path):
    root = Path(path).absolute()
    _plain_path(root, stat.S_ISDIR)
    return root


def _scan(root):
    """Fail closed on any unexpected entry or corrupt receipt; no silent omission."""
    summaries = []
    total = 0
    for path in root.iterdir():
        if len(summaries) >= MAX_RECEIPTS:
            raise HistoryError("Archive receipt limit exceeded.")
        if path.suffix != ".json" or not _is_sha(path.stem, DIGEST):
            raise HistoryError("Unexpected archive entry.")
        raw = _read(path, min(MAX_RECEIPT_BYTES, MAX_ARCHIVE_BYTES - total))
        total += len(raw)
        summary = _summary(raw)
        if summary["raw_sha256"] != path.stem:
            raise HistoryError("Archive filename hash mismatch.")
        summaries.append(summary)
    return sorted(summaries, key=lambda s: s["raw_sha256"]), total


def import_receipt(archive, source):
    """Explicit operator-directed copy; exclusive publication, never overwrite."""
    root = _archive(archive)
    raw = _read(Path(source))
    summary = _summary(raw)
    records, total = _scan(root)
    destination = root / (summary["raw_sha256"] + ".json")
    status = "ALREADY_ARCHIVED"
    if any(record["raw_sha256"] == summary["raw_sha256"] for record in records):
        if _read(destination) != raw:
            raise HistoryError("Existing archive bytes differ.")
    else:
        if len(records) >= MAX_RECEIPTS or total + len(raw) > MAX_ARCHIVE_BYTES:
            raise HistoryError("Archive limit would be exceeded.")
        # Link a complete flushed temporary file under its content address.
        # Unlike replace/rename, link refuses to overwrite an existing target.
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=root, prefix=".incoming-", delete=False) as file:
                temp = Path(file.name)
                file.write(raw)
                file.flush()
                os.fsync(file.fileno())
            try:
                os.link(temp, destination)
            except FileExistsError:
                if _read(destination) != raw:
                    raise HistoryError("Existing archive bytes differ.")
            else:
                status = "ARCHIVED"
        finally:
            if temp is not None:
                temp.unlink()
    return {"type": "repository_progress_archive_import", "version": 1, "status": status,
            "receipt": summary, "interpretation_notice": NOTICE, **AUTHORITY}


def inspect_history(archive, repository, *, base_sha, head_sha):
    """Observe exact edges in a bounded first-parent walk; retain all receipts."""
    root = _archive(archive)
    records, total = _scan(root)
    repo = Path(repository).resolve()
    base, head = _commit(repo, base_sha), _commit(repo, head_sha)
    walk = _git(repo, "rev-list", "--first-parent", "--max-count=" + str(MAX_EDGES + 1),
                head).decode("ascii").splitlines()
    if base not in walk:
        raise HistoryError("Base is not in the bounded first-parent walk from head.")
    chain = list(reversed(walk[:walk.index(base) + 1]))
    if any(not _is_sha(commit) for commit in chain):
        raise HistoryError("Invalid Git walk identity.")
    by_edge = {}
    for record in records:
        by_edge.setdefault((record["base_commit"], record["head_commit"]), []).append(record)
    edges = []
    used = set()
    for parent, child in zip(chain, chain[1:]):
        observations = by_edge.get((parent, child), [])
        used.update(record["raw_sha256"] for record in observations)
        edges.append({"base_commit": parent, "head_commit": child,
                      "coverage": "RECEIPT_PRESENT" if observations else "NO_ARCHIVED_RECEIPT",
                      "observations": observations,
                      "distinct_receipt_hashes": len({r["receipt_sha256"] for r in observations})})
    result = {
        "type": "repository_progress_history", "version": 1,
        "base_commit": base, "head_commit": head, "comparison_scope": "FIRST_PARENT_ADJACENT_EDGES",
        "archive_receipts": len(records), "archive_bytes": total,
        "edges": edges,
        "missing_edge_count": sum(edge["coverage"] == "NO_ARCHIVED_RECEIPT" for edge in edges),
        "other_receipts": [r for r in records if r["raw_sha256"] not in used],
        "semantic_progress": "NOT_EVALUATED", "capability_change": "NOT_EVALUATED",
        "interpretation_notice": NOTICE, **AUTHORITY,
    }
    return {**result, "history_sha256": _digest(_canonical(result))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("import", allow_abbrev=False)
    add.add_argument("--archive", required=True, type=Path)
    add.add_argument("--receipt", required=True, type=Path)
    inspect = commands.add_parser("inspect", allow_abbrev=False)
    inspect.add_argument("--archive", required=True, type=Path)
    inspect.add_argument("--repository", default=".", type=Path)
    inspect.add_argument("--base-sha", required=True)
    inspect.add_argument("--head-sha", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "import":
            report = import_receipt(args.archive, args.receipt)
        else:
            report = inspect_history(args.archive, args.repository,
                                     base_sha=args.base_sha, head_sha=args.head_sha)
        print(json.dumps(report, indent=2, ensure_ascii=True, allow_nan=False))
    except (HistoryError, ProgressError, OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        parser.exit(2, f"PROGRESS_HISTORY_ERROR: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
