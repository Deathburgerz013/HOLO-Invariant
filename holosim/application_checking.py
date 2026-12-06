"""Run declared application checks against a committed source snapshot."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

STANDARD = "envpath-water-reload"
TEST_PATH = "tests/test_envpath_ui.py"
TEST_NAME = "test_background_scene_persists_and_renders_with_reduced_motion[water]"
TEST_ID = f"{TEST_PATH}::{TEST_NAME}"


def _classify_pytest(returncode: int, report: Path) -> tuple[str, str]:
    if not report.is_file():
        return "PENDING", "pytest_report_unavailable"

    cases = ET.parse(report).findall(".//testcase")
    if len(cases) != 1 or cases[0].get("name") != TEST_NAME:
        return "PENDING", "pytest_result_incomplete"

    outcomes = [child.tag for child in cases[0] if child.tag != "properties"]
    if returncode == 1 and outcomes == ["failure"]:
        return "FAILED", "test_failed"
    if outcomes == ["skipped"]:
        return "PENDING", "test_skipped"
    if returncode == 0 and not outcomes:
        return "HELD", "test_passed"
    return "PENDING", "pytest_result_incomplete"


def _run_snapshot(revision: str, repository: Path, temp: Path) -> tuple[str, str]:
    archive = temp / "source.zip"
    source = temp / "source"
    subprocess.run(
        ["git", "--no-replace-objects", "archive", "--format=zip", f"--output={archive}", revision],
        cwd=repository, capture_output=True, check=True, timeout=60,
    )
    with ZipFile(archive) as snapshot:
        # Git stamps ZIP archives made from commits with the commit ID.
        if snapshot.comment != revision.encode("ascii"):
            return "PENDING", "snapshot_revision_mismatch"
        snapshot.extractall(source)

    environment = os.environ.copy()
    for name in ("PYTHONPATH", "PYTEST_ADDOPTS", "PYTEST_PLUGINS"):
        environment.pop(name, None)
    environment["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    report = temp / "pytest.xml"
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", f"--junitxml={report}", TEST_ID],
        cwd=source, env=environment, capture_output=True, timeout=120,
    )
    return _classify_pytest(completed.returncode, report)


def check_application(revision: str, repository: Path) -> dict:
    """Return a bounded result without opening a live chain or handoff."""
    status, reason = "PENDING", "revision_unavailable"
    if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision):
        try:
            with tempfile.TemporaryDirectory(prefix="holo-application-check-") as path:
                status, reason = _run_snapshot(revision, repository, Path(path))
        except subprocess.CalledProcessError:
            # Only Git is called with check=True.
            pass
        except subprocess.TimeoutExpired:
            status, reason = "PENDING", "check_timed_out"
        except (OSError, BadZipFile, ET.ParseError):
            status, reason = "PENDING", "check_evidence_unavailable"

    return {
        "standard": STANDARD,
        "revision": revision,
        "test_id": TEST_ID,
        "status": status,
        "reason": reason,
        "accepted": False,
        "write_authority": "NONE",
        "execution_authority": "NONE",
    }
