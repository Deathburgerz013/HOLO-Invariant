"""Exercise the operator archive with real committed Git endpoints."""
from contextlib import redirect_stdout, redirect_stderr
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from holosim import repository_progress as progress
from holosim import repository_progress_history as history


class RepositoryProgressHistoryTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.archive = self.root / "archive"
        self.archive.mkdir()
        self.git("init")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.first, self.second, self.third = (self.commit(i) for i in range(3))

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args],
                                       stderr=subprocess.DEVNULL).decode().strip()

    def commit(self, value):
        (self.repo / "file.txt").write_text(str(value), encoding="utf-8")
        self.git("add", "file.txt")
        self.git("commit", "-m", str(value))
        return self.git("rev-parse", "HEAD")

    def make(self, base=None, head=None, *, outcome="unknown", collect=False, junit=None):
        return progress.observe(self.repo, base_sha=base or self.first,
                                head_sha=head or self.second, run_outcome=outcome,
                                collect=collect, junit=junit)

    def write(self, report, name="input.json", *, indent=2):
        path = self.root / name
        path.write_bytes((json.dumps(report, indent=indent, ensure_ascii=True) + "\n").encode())
        return path

    def add(self, report, name="input.json", *, indent=2):
        return history.import_receipt(self.archive, self.write(report, name, indent=indent))

    def inspect(self):
        return history.inspect_history(self.archive, self.repo,
                                       base_sha=self.first, head_sha=self.third)

    def test_exact_archive_bytes_and_idempotence(self):
        source = self.write(self.make())
        raw = source.read_bytes()
        first = history.import_receipt(self.archive, source)
        self.assertEqual(first["status"], "ARCHIVED")
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(first["receipt"]["raw_sha256"], digest)
        self.assertEqual(first["receipt"]["bytes"], len(raw))
        target = self.archive / (digest + ".json")
        self.assertEqual(target.read_bytes(), raw)
        self.assertEqual(history.import_receipt(self.archive, source)["status"], "ALREADY_ARCHIVED")
        self.assertEqual(list(self.archive.iterdir()), [target])
        self.assertEqual(source.read_bytes(), raw)
        self.assertFalse(first["accepted"])
        self.assertEqual(first["write_authority"], "NONE")

    def test_missing_edges_and_range_not_promoted(self):
        before = self.git("status", "--porcelain")
        empty = self.inspect()
        self.assertEqual(empty["missing_edge_count"], 2)
        self.add(self.make(self.first, self.third))
        self.assertEqual(self.inspect()["missing_edge_count"], 2)
        self.add(self.make(self.first, self.second))
        result = self.inspect()
        self.assertEqual(result["edges"][0]["coverage"], "RECEIPT_PRESENT")
        self.assertEqual(result["edges"][1]["coverage"], "NO_ARCHIVED_RECEIPT")
        self.assertEqual(result["missing_edge_count"], 1)
        self.assertEqual(len(result["other_receipts"]), 1)
        self.assertEqual(self.git("status", "--porcelain"), before)
        digest = result.pop("history_sha256")
        self.assertEqual(digest, hashlib.sha256(json.dumps(result, sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()).hexdigest())

    def test_repeated_and_differing_reports_are_not_overwritten(self):
        successful = self.make(outcome="success")
        self.add(successful, "first.json")
        self.add(successful, "format.json", indent=None)
        self.add(self.make(outcome="failure"), "failure.json")
        result = self.inspect()["edges"][0]
        self.assertEqual(len(result["observations"]), 3)
        self.assertEqual(result["distinct_receipt_hashes"], 2)
        self.assertEqual({r["reported_run_outcome"] for r in result["observations"]},
                         {"success", "failure"})
        self.assertEqual(len(list(self.archive.iterdir())), 3)

    def test_runtime_marker_and_older_unavailable_receipt_preserved(self):
        empty = self.root / "absent.xml"
        self.add(self.make(outcome="success", junit=empty), "unavailable.json")
        xml = self.root / "suite.xml"
        xml.write_bytes(b'<testsuite><testcase classname="" name="module">'
                        b'<skipped message="collection skipped"/></testcase></testsuite>')
        self.add(self.make(outcome="success", junit=xml), "observed.json")
        observations = self.inspect()["edges"][0]["observations"]
        states = {r["reported_runtime_status"]: r for r in observations}
        self.assertEqual(states["UNAVAILABLE"]["reported_runtime_reason"], "ARTIFACT_NOT_FOUND")
        self.assertEqual(states["RECORDED_ROWS"]["reported_runtime_counts"]["collection_skip_marker"], 1)
        self.assertEqual(states["RECORDED_ROWS"]["reported_runtime_row_count"], 1)
        # Historical version-1 receipts had no diagnostic reason or marker count.
        old = self.make(outcome="success", junit=empty)
        old["runtime"].pop("reason")
        self.rehash(old)
        self.add(old, "old.json")
        self.assertEqual(len(self.inspect()["edges"][0]["observations"]), 3)
        ordinary = self.root / "ordinary.xml"
        ordinary.write_bytes(b'<testsuite><testcase classname="x" name="a"/></testsuite>')
        older_success = self.make(outcome="success", junit=ordinary)
        older_success["runtime"]["counts"].pop("collection_skip_marker")
        self.rehash(older_success)
        imported = self.add(older_success, "older-success.json")
        self.assertNotIn("collection_skip_marker", imported["receipt"]["reported_runtime_counts"])

    def test_collection_loss_preserved_with_successful_observations(self):
        for status, missing in (("LOSS_DETECTED", ["tests/test_a.py::test_a"]),
                                ("PRESERVED", [])):
            with patch.object(progress, "_collection", return_value={
                    "status": status, "added": [], "missing": missing}):
                report = self.make(collect=True)
            self.add(report)
        records = self.inspect()["edges"][0]["observations"]
        self.assertEqual({r["reported_collection_status"] for r in records},
                         {"LOSS_DETECTED", "PRESERVED"})
        self.assertEqual({r["reported_missing_count"] for r in records}, {0, 1})

    def rehash(self, report):
        report.pop("receipt_sha256", None)
        report["receipt_sha256"] = hashlib.sha256(json.dumps(report, sort_keys=True,
            separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()).hexdigest()

    def test_hash_tampering_duplicate_fields_and_authority_rejected(self):
        report = self.make()
        report["runtime"]["run_outcome"] = "success"
        with self.assertRaises(history.HistoryError):
            self.add(report)
        report["accepted"] = 0
        self.rehash(report)
        with self.assertRaises(history.HistoryError):
            self.add(report)
        source = self.write(self.make())
        source.write_bytes(source.read_bytes().replace(b'"version": 1', b'"version": 1, "version": 1', 1))
        with self.assertRaises(history.HistoryError):
            history.import_receipt(self.archive, source)
        self.assertEqual(list(self.archive.iterdir()), [])

    def test_archive_corruption_and_unexpected_entry_fail_closed(self):
        item = self.add(self.make())
        target = self.archive / (item["receipt"]["raw_sha256"] + ".json")
        original = target.read_bytes()
        target.write_bytes(original + b" ")
        with self.assertRaises(history.HistoryError):
            self.inspect()
        target.write_bytes(original)
        unexpected = self.archive / "unexpected.txt"
        unexpected.write_text("not a receipt")
        with self.assertRaises(history.HistoryError):
            self.inspect()
        self.assertEqual(unexpected.read_text(), "not a receipt")

    def test_limits_and_unavailable_base(self):
        source = self.write(self.make())
        with patch.object(history, "MAX_RECEIPT_BYTES", source.stat().st_size - 1):
            with self.assertRaises(history.HistoryError):
                history.import_receipt(self.archive, source)
        with patch.object(history, "MAX_ARCHIVE_BYTES", source.stat().st_size - 1):
            with self.assertRaises(history.HistoryError):
                history.import_receipt(self.archive, source)
        self.add(self.make())
        with patch.object(history, "MAX_RECEIPTS", 1):
            with self.assertRaises(history.HistoryError):
                self.add(self.make(self.second, self.third))
        with patch.object(history, "MAX_EDGES", 1):
            with self.assertRaises(history.HistoryError):
                self.inspect()
        with self.assertRaises(history.HistoryError):
            history.inspect_history(self.archive, self.repo, base_sha=self.third, head_sha=self.first)

    def test_exclusive_publication_failure_no_partial_archive(self):
        source = self.write(self.make())
        with patch.object(history.os, "link", side_effect=OSError("not supported")):
            with self.assertRaises(OSError):
                history.import_receipt(self.archive, source)
        self.assertEqual(list(self.archive.iterdir()), [])
        self.assertTrue(source.is_file())

    def test_cli_and_scope(self):
        source = self.write(self.make())
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(history.main(["import", "--archive", str(self.archive),
                                          "--receipt", str(source)]), 0)
        self.assertEqual(json.loads(stdout.getvalue())["status"], "ARCHIVED")
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(history.main(["inspect", "--archive", str(self.archive),
                          "--repository", str(self.repo), "--base-sha", self.first,
                          "--head-sha", self.third]), 0)
        self.assertEqual(json.loads(stdout.getvalue())["missing_edge_count"], 1)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as failure:
            history.main(["import", "--archive", str(self.archive), "--receipt", str(self.root / "missing")])
        self.assertEqual(failure.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
