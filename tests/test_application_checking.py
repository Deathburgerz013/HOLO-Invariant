import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from holosim.application_checking import STANDARD, TEST_ID, TEST_PATH


@pytest.mark.skipif(shutil.which("git") is None, reason="Git is unavailable")
@pytest.mark.parametrize(
    ("body", "expected", "exit_code"),
    [
        ("assert scene == 'water'", "HELD", 0),
        ("assert scene == 'clock'", "FAILED", 1),
        ("pytest.skip('browser unavailable')", "PENDING", 2),
    ],
)
def test_check_application_runs_only_the_pinned_snapshot(
    tmp_path, monkeypatch, body, expected, exit_code
):
    test_file = tmp_path / TEST_PATH
    test_file.parent.mkdir()
    test_file.write_text(
        "import pytest\n"
        "@pytest.mark.parametrize('scene', ['water'])\n"
        "def test_background_scene_persists_and_renders_with_reduced_motion(scene):\n"
        f"    {body}\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "--", TEST_PATH], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "-c", "commit.gpgsign=false", "commit", "-qm", "fixture"],
        cwd=tmp_path, check=True,
    )
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, text=True,
    ).strip()
    test_file.write_text("raise RuntimeError('working copy must be ignored')\n", encoding="utf-8")
    monkeypatch.setenv("PYTEST_ADDOPTS", "--collect-only")

    result = run_cli(tmp_path, revision)
    assert result.returncode == exit_code, result.stderr
    assert json.loads(result.stdout) == {
        "standard": STANDARD,
        "revision": revision,
        "test_id": TEST_ID,
        "status": expected,
        "reason": {"HELD": "test_passed", "FAILED": "test_failed", "PENDING": "test_skipped"}[expected],
        "accepted": False,
        "write_authority": "NONE",
        "execution_authority": "NONE",
    }
    assert not (tmp_path / "live-chain.jsonl").exists()


def test_check_application_withholds_result_for_an_unresolved_revision(tmp_path):
    result = run_cli(tmp_path, "a" * 40)
    assert result.returncode == 2, result.stderr
    assert json.loads(result.stdout)["reason"] == "revision_unavailable"


def run_cli(repository, revision):
    cli = Path(__file__).resolve().parents[1]
    return subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, sys.argv.pop(1)); "
         "from holosim.holo_cli import main; main()",
         str(cli), "--file", "live-chain.jsonl", "check-application",
         "--standard", STANDARD, "--revision", revision],
        cwd=repository, capture_output=True, text=True, timeout=30,
    )
