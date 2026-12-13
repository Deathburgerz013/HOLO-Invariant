import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from holosim.pytest_correction_snapshot import build_snapshot


def test_snapshot_retains_pytest_error_patch_and_passing_retry(tmp_path):
    case = tmp_path / "test_example.py"
    original = b"""import pytest

@pytest.fixture
def value():
    raise ValueError("fixture could not start")

def test_example(value):
    assert value == 3
"""
    corrected = original.replace(b'raise ValueError("fixture could not start")', b"return 3")
    before = tmp_path / "before.xml"
    retry = tmp_path / "retry.xml"
    patch = tmp_path / "fix.diff"
    patch.write_bytes(
        b"diff --git a/test_example.py b/test_example.py\n"
        b"--- a/test_example.py\n+++ b/test_example.py\n"
        b"@@ -5 +5 @@\n"
        b'-    raise ValueError("fixture could not start")\n+    return 3\n'
    )
    for source, report, exit_code in ((original, before, 1), (corrected, retry, 0)):
        case.write_bytes(source)
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", case.name, f"--junitxml={report}"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == exit_code, result.stdout + result.stderr

    output = tmp_path / "snapshot.json"
    command = [
        sys.executable, "-m", "holosim.pytest_correction_snapshot",
        "--before", str(before), "--patch", str(patch), "--retry", str(retry),
        "--output", str(output),
    ]
    subprocess.run(command, check=True, timeout=30)
    saved = output.read_bytes()
    snapshot = json.loads(saved)
    duplicate = subprocess.run(command, capture_output=True, timeout=30)
    assert duplicate.returncode == 1
    assert output.read_bytes() == saved
    assert snapshot["version"] == 1
    assert snapshot["before"]["outcome"] == "ERROR"
    assert "ValueError" in snapshot["before"]["findings"][0]["detail"]
    assert snapshot["retry"]["outcome"] == "PASSED"
    assert snapshot["association"] == "OPERATOR_SUPPLIED"
    for retained, source in (
        (snapshot["before"]["junit_xml"], before),
        (snapshot["correction_patch"], patch),
        (snapshot["retry"]["junit_xml"], retry),
    ):
        assert base64.b64decode(retained["base64"]) == source.read_bytes()
        assert retained["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()


def test_snapshot_retains_failure_after_retry_and_rejects_multi_case_report(tmp_path):
    report = tmp_path / "report.xml"
    patch = tmp_path / "fix.diff"
    patch.write_bytes(b"correction input")
    case = '<testcase classname="test_example" name="test_example"><failure/></testcase>'
    report.write_text(f"<testsuite>{case}</testsuite>", encoding="utf-8")

    snapshot = build_snapshot(report, patch, report)
    assert snapshot["before"]["outcome"] == snapshot["retry"]["outcome"] == "FAILURE"
    teardown = case.replace("<failure/>", '<error message="teardown error"/>')
    report.write_text(f"<testsuite>{case}{teardown}</testsuite>", encoding="utf-8")
    snapshot = build_snapshot(report, patch, retry=report)
    assert [finding["kind"] for finding in snapshot["before"]["findings"]] == ["FAILURE", "ERROR"]
    other_case = case.replace('name="test_example"', 'name="test_other"')
    report.write_text(f"<testsuite>{case}{other_case}</testsuite>", encoding="utf-8")
    with pytest.raises(ValueError, match="exactly one testcase"):
        build_snapshot(report, patch, report)


def test_retry_without_patch_requires_explicit_cli_choice(tmp_path):
    before = tmp_path / "before.xml"
    retry = tmp_path / "retry.xml"
    output = tmp_path / "snapshot.json"
    report = b'<testsuite><testcase classname="suite" name="test_fetch">%s</testcase></testsuite>'
    before.write_bytes(report % b'<failure message="Connection reset"/>')
    retry.write_bytes(report % b"")
    command = [
        sys.executable, "-m", "holosim.pytest_correction_snapshot",
        "--before", str(before), "--retry", str(retry), "--output", str(output),
    ]
    for arguments in ([], ["--no-patch", "--patch", str(before)]):
        rejected = subprocess.run(command + arguments, capture_output=True, timeout=30)
        assert rejected.returncode == 2
        assert not output.exists()

    subprocess.run(command + ["--no-patch"], check=True, timeout=30)
    snapshot = json.loads(output.read_bytes())
    assert snapshot["version"] == 2
    assert snapshot["correction_patch"] is None
    assert snapshot["before"]["outcome"] == "FAILURE"
    assert snapshot["before"]["findings"][0]["message"] == "Connection reset"
    assert snapshot["retry"]["outcome"] == "PASSED"
    for key, source in (("before", before), ("retry", retry)):
        retained = snapshot[key]["junit_xml"]
        assert base64.b64decode(retained["base64"]) == source.read_bytes()
        assert retained["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()


def test_select_case_from_full_report_and_keep_focused_retry(tmp_path):
    before = tmp_path / "before.xml"
    retry = tmp_path / "retry.xml"
    output = tmp_path / "snapshot.json"
    before.write_bytes(
        b'<testsuites><testsuite>'
        b'<testcase classname="suite" name="test_fetch[offline]">'
        b'<failure message="Connection reset"/></testcase>'
        b'<testcase classname="suite" name="test_fetch[offline]">'
        b'<error message="Cleanup failed"/></testcase>'
        b'<testcase classname="suite" name="test_fetch[online]">'
        b'<failure message="Unrelated failure"/></testcase>'
        b'</testsuite></testsuites>'
    )
    retry.write_bytes(
        b'<testsuite><testcase classname="suite" name="test_fetch[offline]"/></testsuite>'
    )
    command = [
        sys.executable, "-m", "holosim.pytest_correction_snapshot",
        "--before", str(before), "--no-patch", "--retry", str(retry),
        "--output", str(output),
    ]
    for selection in ([], ["--before-case", "suite", "test_fetch"]):
        rejected = subprocess.run(command + selection, capture_output=True, timeout=30)
        assert rejected.returncode == 1
        assert not output.exists()

    subprocess.run(
        command + ["--before-case", "suite", "test_fetch[offline]"],
        check=True, timeout=30,
    )
    snapshot = json.loads(output.read_bytes())
    assert snapshot["before"]["name"] == "test_fetch[offline]"
    assert snapshot["before"]["outcome"] == "ERROR"
    assert [finding["message"] for finding in snapshot["before"]["findings"]] == [
        "Connection reset", "Cleanup failed",
    ]
    assert snapshot["retry"]["outcome"] == "PASSED"
    for side, source in (("before", before), ("retry", retry)):
        retained = snapshot[side]["junit_xml"]
        assert base64.b64decode(retained["base64"]) == source.read_bytes()
        assert retained["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()

    selected_retry = build_snapshot(
        before, None, before,
        before_case=("suite", "test_fetch[offline]"),
        retry_case=("suite", "test_fetch[online]"),
    )
    assert selected_retry["retry"]["findings"][0]["message"] == "Unrelated failure"


@pytest.fixture
def recorded(tmp_path):
    before = tmp_path / "before.xml"
    retry = tmp_path / "retry.xml"
    patch = tmp_path / "change.patch"
    patch.write_bytes(b"change\r\n")
    before.write_bytes(
        b'<testsuite><testcase classname="a" name="other"/>'
        b'<testcase classname="a" name="x"><failure>bad</failure></testcase>'
        b'<testcase classname="a" name="x"><error message="cleanup"/></testcase></testsuite>'
    )
    retry.write_bytes(
        b'<testsuite><testcase classname="a" name="other"><failure/></testcase>'
        b'<testcase classname="a" name="y"/></testsuite>'
    )
    return before, patch, retry


@pytest.mark.parametrize("version", [1, 2])
def test_verify_read_only(recorded, version, tmp_path):
    before, patch, retry = recorded
    snapshot = build_snapshot(before, patch if version == 1 else None, retry,
                              before_case=("a", "x"), retry_case=("a", "y"))
    for source in recorded:
        source.unlink()
    path = tmp_path / "snapshot.json"
    raw = json.dumps(snapshot).encode()
    path.write_bytes(raw)
    command = [sys.executable, "-m", "holosim.pytest_correction_snapshot", "--verify", str(path)]
    result = subprocess.run(command, capture_output=True, check=True)
    assert json.loads(result.stdout) == {
        "check": "INTERNAL_CONSISTENCY_ONLY", "version": version,
        "snapshot_sha256": hashlib.sha256(raw).hexdigest(),
        "before": "ERROR", "retry": "PASSED", "truth_claimed": False,
        "accepted": False, "execution_authority": "NONE", "write_authority": "NONE",
    }
    assert path.read_bytes() == raw
    path.write_bytes(b'{"version":1,' + raw[1:])
    rejected = subprocess.run(command, capture_output=True)
    assert rejected.returncode == 1 and b"duplicate" in rejected.stderr
    assert not rejected.stdout


@pytest.mark.parametrize("field,value", [
    ("before.outcome", "FAILURE"), ("before.findings", []), ("retry.name", "other"),
    ("retry.junit_xml.sha256", "0" * 64), ("before.junit_xml.base64", "!"),
    ("correction_patch.base64", "YmFk"), ("correction_patch", None),
    ("version", 2), ("version", True), ("accepted", 0), ("truth_claimed", True),
    ("execution_authority", "RUN"), ("write_authority", "WRITE"),
    ("interpretation_notice", "fixed"), ("extra", 1),
])
def test_verify_rejects_altered_snapshot(recorded, field, value, tmp_path):
    from holosim.pytest_correction_snapshot import verify_snapshot

    snapshot = build_snapshot(*recorded, before_case=("a", "x"), retry_case=("a", "y"))
    target = snapshot
    *parents, key = field.split(".")
    for parent in parents:
        target = target[parent]
    target[key] = value
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    with pytest.raises(ValueError):
        verify_snapshot(path)


def test_history_preserves_retries_without_counting_same_original_twice(recorded, tmp_path):
    from holosim.pytest_correction_snapshot import build_history

    before, patch, retry = recorded

    def save(label, change):
        snapshot = build_snapshot(before, change, retry, before_case=("a", "x"),
                                  retry_case=("a", "y"))
        path = tmp_path / label
        path.write_bytes(json.dumps(snapshot).encode())
        return path

    first = save("one", None)
    copy = tmp_path / "reformatted"
    copy.write_bytes(json.dumps(json.loads(first.read_bytes()), indent=2).encode())
    retry.write_bytes(b'<testsuite><testcase classname="a" name="y"><error/></testcase></testsuite>')
    second = save("two", patch)
    paths = [first, first, copy, second]
    history = build_history(paths)
    assert history == build_history(paths[::-1])
    assert history["unique_snapshots"] == 3
    group, = history["groups"]
    assert group["distinct_before_reports"] == 1
    assert group["repeated_diagnostic"] is False
    assert {r["retry_outcome"] for r in group["records"]} == {"PASSED", "ERROR"}
    assert {r["patch_sha256"] for r in group["records"]} == {
        None, hashlib.sha256(patch.read_bytes()).hexdigest()
    }
    assert {r["snapshot_sha256"] for r in group["records"]} == {
        hashlib.sha256(p.read_bytes()).hexdigest() for p in paths
    }
    before.write_bytes(before.read_bytes().replace(b"<testsuite>", b'<testsuite time="2">'))
    third = save("three", None)
    group, = build_history(paths + [third])["groups"]
    assert group["distinct_before_reports"] == 2
    assert group["repeated_diagnostic"] is True
    assert [f["kind"] for f in group["findings"]] == ["FAILURE", "ERROR"]


@pytest.mark.parametrize("old,new", [
    (b"bad", b"other detail"), (b"cleanup", b"other message"),
    (b"failure", b"error"), (b'name="x"', b'name="z"'), (b'classname="a"', b'classname="b"'),
])
def test_history_separates_changed_case_or_finding(recorded, tmp_path, old, new):
    from holosim.pytest_correction_snapshot import build_history

    before, patch, retry = recorded
    paths = []
    for index, identity in enumerate([("a", "x"), ("b" if b"classname" in old else "a",
                                                    "z" if old == b'name="x"' else "x")]):
        snap = build_snapshot(before, patch, retry, before_case=identity, retry_case=("a", "y"))
        paths.append(tmp_path / str(index))
        paths[-1].write_bytes(json.dumps(snap).encode())
        before.write_bytes(before.read_bytes().replace(old, new))
    assert len(build_history(paths)["groups"]) == 2


def test_history_cli_no_partial_result_or_unwarranted_recurrence(recorded, tmp_path):
    before, _, retry = recorded
    command = [sys.executable, "-m", "holosim.pytest_correction_snapshot", "--history"]
    paths = []
    for index in range(2):
        before.write_bytes(b'<testsuite><testcase classname="a" name="x"><failure/>'
                           b'</testcase></testsuite>' + b" " * index)
        snap = build_snapshot(before, None, retry, retry_case=("a", "y"))
        path = tmp_path / str(index)
        path.write_bytes(json.dumps(snap).encode())
        paths.append(str(path))
    originals = [p.read_bytes() for p in sorted(tmp_path.iterdir())]
    output = json.loads(subprocess.check_output(command + paths))
    assert output["groups"][0]["repeated_diagnostic"] is False
    assert output["accepted"] is output["truth_claimed"] is False
    assert output["write_authority"] == output["execution_authority"] == "NONE"
    assert [p.read_bytes() for p in sorted(tmp_path.iterdir())] == originals
    snap["retry"]["outcome"] = "FAILURE"
    path.write_bytes(json.dumps(snap).encode())
    result = subprocess.run(command + paths, capture_output=True)
    assert result.returncode == 1 and not result.stdout
    assert b"summary differs" in result.stderr


def _lookup_record(paths, destination, *, patched=False):
    before, patch, retry = paths
    snapshot = build_snapshot(before, patch if patched else None, retry,
                              before_case=("a", "x"), retry_case=("a", "y"))
    destination.write_bytes(json.dumps(snapshot).encode())
    return destination


def test_lookup_cli_distinguishes_same_report_and_retry_records(recorded, tmp_path):
    before, patch, retry = recorded
    first = _lookup_record(recorded, tmp_path / "first.json")
    retry.write_bytes(b'<testsuite><testcase classname="a" name="y"><error/></testcase></testsuite>')
    second = _lookup_record(recorded, tmp_path / "second.json", patched=True)
    before.write_bytes(before.read_bytes().replace(b"<testsuite>", b'<testsuite time="3">'))
    same = _lookup_record(recorded, tmp_path / "same.json")
    originals = {p: p.read_bytes() for p in tmp_path.iterdir()}
    command = [sys.executable, "-m", "holosim.pytest_correction_snapshot",
               "--lookup", str(before), "--case", "a", "x", "--history"]
    paths = list(map(str, (same, first, first, second)))
    output = json.loads(subprocess.check_output(command + paths))
    assert output == json.loads(subprocess.check_output(command + paths[::-1]))
    assert output["current"]["outcome"] == "ERROR"
    assert output["current"]["xml_sha256"] == hashlib.sha256(originals[before]).hexdigest()
    assert output["unique_snapshots_checked"] == 3
    assert output["same_report_snapshot_sha256"] == [hashlib.sha256(originals[same]).hexdigest()]
    assert output["distinct_matching_reports"] == 1
    assert len(output["matches"]) == 2
    assert {(r["patch_sha256"], r["retry_outcome"]) for r in output["matches"]} == {
        (None, "PASSED"), (hashlib.sha256(originals[patch]).hexdigest(), "ERROR")
    }
    assert output["accepted"] is output["truth_claimed"] is False
    assert output["execution_authority"] == output["write_authority"] == "NONE"
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == originals
    same.write_bytes(b"{}")
    result = subprocess.run(command + paths[::-1], capture_output=True)
    assert result.returncode == 1 and not result.stdout


@pytest.mark.parametrize("identity,old,new", [
    (("a", "x"), b"bad", b"new detail"),
    (("a", "x"), b"cleanup", b"changed"),
    (("a", "z"), b'name="x"', b'name="z"'),
    (("a", "x"), b"bad", b"bad"),
])
def test_lookup_excludes_different_findings_identity_or_same_file(recorded, tmp_path, identity, old, new):
    from holosim.pytest_correction_snapshot import lookup_diagnostic

    source = _lookup_record(recorded, tmp_path / "original.json")
    before = recorded[0]
    before.write_bytes(before.read_bytes().replace(old, new))
    result = lookup_diagnostic(before, [source], case=identity)
    assert result["matches"] == []
    assert result["distinct_matching_reports"] == 0
    assert len(result["same_report_snapshot_sha256"]) == int(old == new)


@pytest.mark.parametrize("child", [b"", b"<skipped/>", b'<failure message=" "> </failure>'])
def test_lookup_requires_diagnostic(recorded, tmp_path, child):
    from holosim.pytest_correction_snapshot import lookup_diagnostic

    source = _lookup_record(recorded, tmp_path / "original.json")
    before = recorded[0]
    before.write_bytes(b'<testsuite><testcase classname="a" name="x">' + child
                       + b'</testcase></testsuite>')
    with pytest.raises(ValueError, match="nonblank"):
        lookup_diagnostic(before, [source])


def test_lookup_single_case_patchless_retry(recorded, tmp_path):
    from holosim.pytest_correction_snapshot import lookup_diagnostic

    before, _, retry = recorded
    prefix = b'<testsuite><testcase classname="suite" name="test_post">'
    suffix = b'</testcase></testsuite>'
    before.write_bytes(prefix + b'<failure message="WinError 10053"/>' + suffix)
    retry.write_bytes(prefix + suffix)
    source = tmp_path / "snapshot.json"
    source.write_bytes(json.dumps(build_snapshot(before, None, retry)).encode())
    current = tmp_path / "current.xml"
    current.write_bytes(before.read_bytes().replace(b'<testsuite>', b'<testsuite time="4">'))
    result = lookup_diagnostic(current, [source])
    assert result["current"]["outcome"] == "FAILURE"
    assert result["distinct_matching_reports"] == 1
    match, = result["matches"]
    assert match["snapshot_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert match["patch_sha256"] is None
    assert match["retry_outcome"] == "PASSED"


def _diagnostic_run(tmp_path, source, *options):
    case = tmp_path / "test_sample.py"
    case.write_text(source, encoding="utf-8")
    # Keep pytest node IDs relative to the generated suite, even on another drive.
    env = os.environ.copy()
    root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (root, env.get("PYTHONPATH"))))
    return subprocess.run([
        sys.executable, "-m", "pytest", "-p", "holosim.pytest_suite_diagnostics",
        "-q", "--tb=short", "--rootdir=.", "--junitxml=run.xml", *options, case.name,
    ], cwd=tmp_path, env=env, capture_output=True, timeout=60)


def test_auto_failure_and_teardown_error_preserve_exit_and_bytes(tmp_path):
    result = _diagnostic_run(tmp_path, """import pytest

@pytest.fixture
def resource():
    yield
    raise RuntimeError("cleanup")

def test_one(resource):
    assert False

def test_two():
    assert False

def test_three():
    pass

@pytest.mark.xfail
def test_four():
    assert False
""")
    assert result.returncode == 1, result.stderr
    data = json.loads((tmp_path / "run.xml.diagnostics.json").read_bytes())
    raw = (tmp_path / "run.xml").read_bytes()
    assert base64.b64decode(data["junit_xml"]["base64"]) == raw
    assert data["junit_xml"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert data["truth_claimed"] is data["accepted"] is False
    assert data["execution_authority"] == data["write_authority"] == "NONE"
    first, second = data["problems"]
    assert [item["current"]["classname"] for item in (first, second)] == ["test_sample"] * 2
    assert first["status"] == second["status"] == "NO_HISTORY_SUPPLIED"
    assert [f["kind"] for f in first["current"]["findings"]] == ["FAILURE", "ERROR"]
    assert first["current"]["outcome"] == "ERROR"
    assert second["current"]["name"] == "test_two"
    assert b"NO_HISTORY_SUPPLIED" in result.stderr


def test_auto_success_and_report_reuse(tmp_path):
    source = "def test_ok(): pass"
    assert _diagnostic_run(tmp_path, source).returncode == 0
    assert not (tmp_path / "run.xml.diagnostics.json").exists()
    raw = (tmp_path / "run.xml").read_bytes()
    assert _diagnostic_run(tmp_path, source).returncode == 4
    assert (tmp_path / "run.xml").read_bytes() == raw


def test_auto_invalid_history_preserves_pytest_failure(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"{}")
    result = _diagnostic_run(tmp_path, "def test_bad(): assert False", "--holo-history", str(bad))
    assert result.returncode == 1
    assert b"HOLO diagnostics unavailable" in result.stderr
    assert b"<failure" in (tmp_path / "run.xml").read_bytes()
    assert not (tmp_path / "run.xml.diagnostics.json").exists()


def test_auto_refuses_existing_companion(tmp_path):
    output = tmp_path / "run.xml.diagnostics.json"
    output.write_bytes(b"keep")
    result = _diagnostic_run(tmp_path, "def test_bad(): assert False")
    assert result.returncode == 1
    assert b"HOLO diagnostics unavailable" in result.stderr
    assert output.read_bytes() == b"keep"


def test_auto_matching_history_in_real_pytest_run(tmp_path):
    source = "def test_bad(): assert False"
    assert _diagnostic_run(tmp_path, source).returncode == 1
    report = tmp_path / "run.xml"
    before = tmp_path / "before.xml"
    report.rename(before)
    (tmp_path / "run.xml.diagnostics.json").rename(tmp_path / "first.json")
    retry = tmp_path / "retry.xml"
    retry.write_bytes(b'<testsuite><testcase classname="a" name="y"/></testsuite>')
    path = tmp_path / "snapshot.json"
    path.write_bytes(json.dumps(build_snapshot(before, None, retry)).encode())
    result = _diagnostic_run(tmp_path, source, "--holo-history", str(path))
    assert result.returncode == 1
    assert b"patch=none supplied retry=PASSED" in result.stderr
    data = json.loads((tmp_path / "run.xml.diagnostics.json").read_bytes())
    problem, = data["problems"]
    assert problem["distinct_matching_reports"] == 1
    assert problem["matches"][0]["retry_name"] == "y"


def test_auto_comparison_and_unmatchable_cases(recorded, tmp_path):
    from holosim.pytest_suite_diagnostics import diagnose

    source = _lookup_record(recorded, tmp_path / "prior.json", patched=True)
    before = recorded[0]
    same, = diagnose(before, [source])["problems"]
    assert not same["matches"] and len(same["same_report_snapshot_sha256"]) == 1
    before.write_bytes(before.read_bytes().replace(b"</testsuite>", (
        b'<testcase classname="a" name="empty"><failure/></testcase>'
        b'<testcase name="collection"><error>setup</error></testcase></testsuite>'
    )))
    data = diagnose(before, [source, source])
    assert data["unique_snapshots_checked"] == 1
    match, blank, missing = data["problems"]
    assert match["matches"][0]["patch_sha256"] == hashlib.sha256(recorded[1].read_bytes()).hexdigest()
    assert blank["status"] == "BLANK_DIAGNOSTIC"
    assert missing["status"] == "MISSING_IDENTITY"
