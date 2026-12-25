"""Real Git fixtures for bounded repository comparison and report output."""
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from holosim import repository_progress as progress
from holosim.pytest_collection_continuity import (
    compare_pytest_collections, observe_pytest_collection,
)


class RepositoryProgressTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.put("holosim/a.py", "x = 1\n")
        self.put("tests/test_a.py", "def test_a(): pass\n")
        self.base = self.commit("first")
        self.put("holosim/a.py", "x = 2\n")
        (self.repo / "tests/test_a.py").unlink()
        self.put("tests/test_b.py", "def test_b(): pass\n")
        self.put("docs/note.md", "note\n")
        self.head = self.commit("next")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args],
                                       stderr=subprocess.DEVNULL).decode().strip()

    def put(self, path, text):
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-m", message)
        return self.git("rev-parse", "HEAD")

    def test_committed_tree_ignores_dirty_checkout(self):
        self.put("holosim/a.py", "dirty")
        self.put("untracked.txt", "untracked")
        before = self.git("status", "--porcelain")
        result = progress.observe(self.repo)
        self.assertEqual(result["base_commit"], self.base)
        self.assertEqual(result["head_commit"], self.head)
        self.assertEqual(result["tree"]["counts"]["tests"], {"ADDED": 1, "REMOVED": 1, "MODIFIED": 0})
        self.assertEqual(result["tree"]["counts"]["implementation"]["MODIFIED"], 1)
        self.assertEqual(result["tree"]["counts"]["documentation"]["ADDED"], 1)
        self.assertEqual(result["collection"]["status"], "NOT_REQUESTED")
        self.assertEqual(result["runtime"]["baseline_outcomes"], "UNKNOWN")
        self.assertEqual(result["semantic_progress"], "NOT_EVALUATED")
        self.assertEqual(result, progress.observe(self.repo / "holosim"))
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["write_authority"], "NONE")
        digest = result.pop("receipt_sha256")
        self.assertEqual(digest, hashlib.sha256(json.dumps(result, sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()).hexdigest())

    def test_explicit_range_and_identical(self):
        self.put("docs/another.md", "next")
        third = self.commit("third")
        result = progress.observe(self.repo, base_sha=self.base, head_sha=third)
        self.assertEqual(result["comparison_scope"], "ENDPOINTS_ONLY")
        self.assertEqual(result["tree"]["counts"]["documentation"]["ADDED"], 2)
        same = progress.observe(self.repo, base_sha=self.head, head_sha=self.head)
        self.assertEqual(same["tree"]["changes"], [])

    def test_root_missing_and_nonancestor(self):
        root = progress.observe(self.repo, head_sha=self.base, collect=True)
        self.assertEqual(root["tree"]["status"], "UNKNOWN")
        self.assertEqual(root["collection"]["status"], "UNAVAILABLE")
        bad = progress.observe(self.repo, base_sha="0"*40)
        self.assertEqual(bad["tree"]["status"], "UNKNOWN")
        unrelated = progress.observe(self.repo, base_sha=self.head, head_sha=self.base)
        self.assertEqual(unrelated["ancestry"], "UNKNOWN_OR_NON_ANCESTOR")
        self.assertEqual(unrelated["tree"]["status"], "UNKNOWN")

    def test_invalid_head_rejected(self):
        for invalid in ("--help", ""):
            with self.assertRaises(progress.ProgressError):
                progress.observe(self.repo, head_sha=invalid)

    def test_collection_uses_committed_detached_worktree(self):
        self.put("holosim/a.py", "dirty")
        worktrees = self.git("worktree", "list")
        baseline = observe_pytest_collection(node_ids=["literal:old"])
        current = observe_pytest_collection(node_ids=["literal:new"])
        def compare(checkout, base):
            self.assertEqual(base, self.base)
            self.assertEqual((checkout / "holosim/a.py").read_text().strip(), "x = 2")
            self.assertNotEqual(checkout, self.repo)
            return compare_pytest_collections(previous=baseline, current=current)
        with patch.object(progress, "compare_revisions", side_effect=compare):
            r = progress.observe(self.repo, collect=True)
        self.assertEqual(r["collection"]["status"], "LOSS_DETECTED")
        self.assertEqual(r["collection"]["previous_count"], r["collection"]["current_count"])
        self.assertEqual(r["collection"]["missing"], ["literal:old"])
        self.assertEqual(r["collection"]["added"], ["literal:new"])
        self.assertEqual(self.git("worktree", "list"), worktrees)
        self.assertEqual((self.repo / "holosim/a.py").read_text(), "dirty")

    def test_failed_collection_not_zero(self):
        worktrees = self.git("worktree", "list")
        with patch.object(progress, "compare_revisions", side_effect=progress.CollectionGateError("failure")):
            r = progress.observe(self.repo, collect=True)
        self.assertEqual(r["collection"]["status"], "UNAVAILABLE")
        self.assertNotIn("current_count", r["collection"])
        self.assertEqual(self.git("worktree", "list"), worktrees)

    def test_junit_rows_not_claimed_pass_count(self):
        report = self.root / "test.xml"
        raw = b'<testsuite><testcase classname="x" name="a"/><testcase classname="x" name="b"><failure/></testcase><testcase classname="x" name="b"><error/></testcase><testcase classname="x" name="c"><skipped/></testcase><testcase classname="x" name="d"><skipped type="pytest.xfail"/></testcase></testsuite>'
        report.write_bytes(raw)
        r = progress.observe(self.repo, junit=report, run_outcome="failure")["runtime"]
        self.assertEqual(r["counts"], {"no_failure_error_or_skip": 1, "failure": 1, "error": 1,
                                       "skipped": 1, "xfail_marker": 1, "collection_skip_marker": 0})
        self.assertEqual(r["junit_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(r["row_count"], 5)
        self.assertEqual(r["association"], "CALLER_SUPPLIED_NOT_AUTHENTICATED")
        self.assertEqual(report.read_bytes(), raw)

    def test_collection_skip_marker_is_a_separate_runtime_row(self):
        report = self.root / "test.xml"
        # Synthetic fixture of the observed pytest marker shape. The text
        # is deliberately arbitrary; neither its truth nor identity is used.
        marker = (b'<testcase classname="" name="tests.test_envpath_ui" time="0.000">'
                  b'<skipped message="collection skipped">unverified detail</skipped></testcase>')
        for additional, passed, skipped in (
            (b"", 0, 0),
            (b'<testcase classname="x" name="ok"/><testcase classname="x" name="ordinary">'
             b'<skipped message="collection skipped"/></testcase>', 1, 1),
        ):
            raw = b"<testsuites><testsuite>" + marker + additional + b"</testsuite></testsuites>"
            report.write_bytes(raw)
            receipt = progress.observe(self.repo, junit=report, run_outcome="success")
            runtime = receipt["runtime"]
            self.assertEqual(runtime["status"], "RECORDED_ROWS")
            self.assertEqual(runtime["counts"], {"no_failure_error_or_skip": passed,
                             "failure": 0, "error": 0, "skipped": skipped, "xfail_marker": 0,
                             "collection_skip_marker": 1})
            self.assertEqual(runtime["row_count"], sum(runtime["counts"].values()))
            self.assertEqual(runtime["junit_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(report.read_bytes(), raw)
            self.assertEqual(receipt["collection"]["status"], "NOT_REQUESTED")
            self.assertFalse(receipt["accepted"])
            self.assertEqual(receipt["write_authority"], "NONE")
            self.assertNotIn("unverified detail", json.dumps(receipt))
            digest = receipt.pop("receipt_sha256")
            self.assertEqual(digest, hashlib.sha256(json.dumps(receipt, sort_keys=True,
                             separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()).hexdigest())

    def test_collection_skip_exception_rejects_ambiguous_rows(self):
        report = self.root / "test.xml"
        marker = b'<skipped message="collection skipped"/>'
        for attrs, body in (
            (b'name="module"', marker),
            (b'classname=""', marker),
            (b'classname="" name=""', marker),
            (b'classname="" name=" "', marker),
            (b'classname="" name="module"', b""),
            (b'classname="" name="module"', b"<failure/>"),
            (b'classname="" name="module"', b"<error/>"),
            (b'classname="" name="module"', b"<skipped/>"),
            (b'classname="" name="module"', b'<skipped message="Collection skipped"/>'),
            (b'classname="" name="module"', b'<skipped message="collection skipped" type="pytest.xfail"/>'),
            (b'classname="" name="module"', marker + b"<failure/>"),
            (b'classname="" name="module"', marker + b"<error/>"),
            (b'classname="" name="module"', marker + marker),
            (b'classname="" name="module"', marker + b"<system-out/>"),
            (b'classname="" name="module"', b'<skipped message="collection skipped"><failure/></skipped>'),
        ):
            with self.subTest(attrs=attrs, body=body):
                raw = (b'<testsuite><testcase classname="x" name="ok"/>'
                       b"<testcase " + attrs + b">" + body + b"</testcase></testsuite>")
                report.write_bytes(raw)
                runtime = progress._runtime(report, "success")
                self.assertEqual(runtime["status"], "UNAVAILABLE")
                self.assertEqual(runtime["reason"], "MISSING_TESTCASE_IDENTITY")
                for field in ("counts", "row_count", "junit_sha256"):
                    self.assertNotIn(field, runtime)
                self.assertEqual(report.read_bytes(), raw)

    def test_bad_junit_is_unavailable(self):
        report = self.root / "test.xml"
        examples = (
            (b"", "EMPTY_ARTIFACT"),
            (b"\xff", "INVALID_UTF8"),
            (b"<invalid", "INVALID_XML"),
            (b"<testsuite/>", "NO_TESTCASE_ROWS"),
            (b"<other/>", "NO_TESTCASE_ROWS"),
            (b"<!DOCTYPE x><testsuite/>", "UNSUPPORTED_XML"),
            (b'<testsuite><testcase name="x"/></testsuite>', "MISSING_TESTCASE_IDENTITY"),
            (b'<testsuite><testcase classname="x"/></testsuite>', "MISSING_TESTCASE_IDENTITY"),
            (b'<testsuite><testcase classname="x" name="ok"/><testcase name="bad"/></testsuite>',
             "MISSING_TESTCASE_IDENTITY"),
        )
        for raw, reason in examples:
            with self.subTest(reason=reason, raw=raw):
                report.write_bytes(raw)
                r = progress.observe(self.repo, junit=report)["runtime"]
                self.assertEqual(r["status"], "UNAVAILABLE")
                self.assertEqual(r["reason"], reason)
                for field in ("counts", "row_count", "junit_sha256"):
                    self.assertNotIn(field, r)
                self.assertEqual(report.read_bytes(), raw)
        missing = progress.observe(self.repo, junit=self.root/"missing")["runtime"]
        self.assertEqual(missing["status"], "UNAVAILABLE")
        self.assertEqual(missing["reason"], "ARTIFACT_NOT_FOUND")
        with patch.object(progress, "_read_artifact", side_effect=PermissionError("private path")):
            denied = progress.observe(self.repo, junit=report)["runtime"]
        self.assertEqual(denied["reason"], "ARTIFACT_READ_FAILED")
        self.assertNotIn("private path", json.dumps(denied))

    def test_runtime_limits_remain_bounded(self):
        report = self.root / "test.xml"
        raw = b'<testsuite><testcase classname="x" name="a"/></testsuite>'
        report.write_bytes(raw)
        with patch("holosim.pytest_correction_snapshot.MAX_ARTIFACT_BYTES", len(raw)):
            self.assertEqual(progress._runtime(report, "success")["status"], "RECORDED_ROWS")
        with patch("holosim.pytest_correction_snapshot.MAX_ARTIFACT_BYTES", len(raw)-1):
            r = progress._runtime(report, "success")
        self.assertEqual(r["status"], "UNAVAILABLE")
        self.assertEqual(r["reason"], "ARTIFACT_TOO_LARGE")
        self.assertNotIn("counts", r)
        report.write_bytes(b'<testsuite>' + b'<testcase classname="x" name="a"/>' * 3 + b'</testsuite>')
        with patch.object(progress, "MAX_PATHS", 1):
            r = progress._runtime(report, "success")
        self.assertEqual(r["reason"], "TESTCASE_ROW_LIMIT")
        self.assertNotIn("row_count", r)

    def test_runtime_reason_reaches_summary_and_receipt(self):
        out = self.root / "progress.json"
        output = io.StringIO()
        with redirect_stdout(output):
            code = progress.main(["--repository", str(self.repo), "--junit",
                                  str(self.root / "missing"), "--run-outcome", "success",
                                  "--output", str(out)])
        self.assertEqual(code, 0)
        self.assertIn("Runtime: UNAVAILABLE | run outcome: success", output.getvalue())
        self.assertIn("Runtime reason: ARTIFACT_NOT_FOUND", output.getvalue())
        receipt = json.loads(out.read_text())
        self.assertEqual(receipt["runtime"]["reason"], "ARTIFACT_NOT_FOUND")
        self.assertFalse(receipt["accepted"])
        self.assertEqual(receipt["write_authority"], "NONE")
        digest = receipt.pop("receipt_sha256")
        self.assertEqual(digest, hashlib.sha256(json.dumps(receipt, sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()).hexdigest())

    def test_export_exclusive_and_gate_status(self):
        out = self.root / "progress.json"
        args = ["--repository", str(self.repo), "--collect", "--require-preserved", "--output", str(out)]
        for status, code in (("LOSS_DETECTED", 1), ("UNAVAILABLE", 2), ("PRESERVED", 0)):
            with patch.object(progress, "_collection", return_value={"status": status}):
                self.assertEqual(progress.main(args), code)
                self.assertEqual(json.loads(out.read_text())["collection"]["status"], status)
                original = out.read_bytes()
                self.assertEqual(progress.main(args), 2)
                self.assertEqual(out.read_bytes(), original)
                out.unlink()

    def test_tree_limits(self):
        with patch.object(progress, "MAX_PATHS", 1):
            r = progress.observe(self.repo)
        self.assertEqual(r["tree"]["status"], "UNKNOWN")
        with patch.object(progress, "MAX_TREE_BYTES", 1):
            r = progress.observe(self.repo)
        self.assertEqual(r["tree"]["status"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
