"""Descriptive phases with verified recording and profile inputs."""

import hashlib
import json
from pathlib import Path
import threading

import pytest

from holosim import envpath_hardware as hw
from holosim.envpath import EnvPathWorkspace, make_server
from holosim.hardware_correlation import describe_phase
from holosim.hardware_inventory import _capacity
from holosim.hardware_recording import encode, export_recording

MIB = 1024**2
FLAGS = dict(accepted=False, truth_claimed=False, execution_authority="NONE", write_authority="NONE")
PROFILE = encode(dict(type="hardware_workload_profile", version=1, **FLAGS,
                      budget=dict(workers=2, physical_cores=1, ram_mib=2,
                                  ram_per_worker_mib=1, gpu_mib=4))) + " \r\n"


def sample(i, cpu=0, free=8*MIB):
    return dict(type="hardware_sample", version=1, check="OBSERVATION_ONLY",
                completed_utc=f"2026-01-01T12:30:{i:02d}+00:00",
                cpu_percent=cpu, gpu_index=0, gpu_percent=None,
                ram=_capacity(16*MIB, free), vram=_capacity(None, None),
                working_volume=_capacity(2**63-1, 2**53+1), **FLAGS)


def recording(*samples):
    return export_recording([encode(s) for s in samples])["text"]


def test_counts_and_binding(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail("unexpected probe or file access")

    monkeypatch.setattr(hw, "sample", refuse)
    monkeypatch.setattr(hw, "inventory", refuse)
    monkeypatch.setattr(Path, "open", refuse)
    text = recording(sample(0), sample(1, 20, 0), sample(2, None, None))
    report = describe_phase("workload", PROFILE, 2, text)
    assert report["profile_source"]["sha256"] == hashlib.sha256(PROFILE.encode()).hexdigest()
    assert report["recording"]["file_sha256"] == hashlib.sha256(text.encode()).hexdigest()
    assert report["required"]["ram_bytes"] == 8*MIB
    assert report["required"]["physical_cores"] == 2
    assert report["topology_check"] == "UNOBSERVED"
    assert report["recording"]["stats"]["cpu_percent"]["mean"] == 10
    counts = report["free_capacity_counts"]
    assert counts["ram"] == dict(MEETS=1, DEFICIT=1, UNKNOWN=1, NOT_SPECIFIED=0)
    assert counts["vram"]["UNKNOWN"] == 3
    assert counts["working_volume"]["NOT_SPECIFIED"] == 3
    assert FLAGS.items() <= report.items()


@pytest.mark.parametrize("phase", ["baseline", "workload", "recovery"])
def test_full_request(phase):
    data = dict(action="phase", profile=PROFILE, instances=1, phase=phase,
                recording=recording(*(sample(i) for i in range(60))))
    raw = encode(data).encode()
    assert len(raw) <= 65536
    response = hw.hardware_request(raw)
    assert response["view"]["recording"]["count"] == "60"
    assert json.loads(response["evidence"]) == describe_phase(phase, PROFILE, 1, data["recording"])
    assert FLAGS.items() <= response.items()


@pytest.mark.parametrize("edit", [
    dict(phase="other"), dict(instances=True), dict(instances=0), dict(instances=2**62),
    dict(profile="C:/data.json"), dict(profile=PROFILE.replace("false", "true")),
    dict(recording=recording(sample(0))+" "), dict(command="run"),
])
def test_invalid(edit):
    data = dict(action="phase", profile=PROFILE, instances=1,
                phase="baseline", recording=recording(sample(0)))
    with pytest.raises(ValueError):
        hw.hardware_request(encode({**data, **edit}).encode())


def test_browser(tmp_path, monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    chain = tmp_path/"chain.jsonl"
    server = make_server(EnvPathWorkspace(chain), port=0, projects_file=tmp_path/"projects.sqlite3")
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    monkeypatch.setattr(hw, "sample", lambda: sample(0))
    try:
        with playwright.sync_playwright() as runtime:
            browser = runtime.chromium.launch(channel="chrome")
            page = browser.new_page()
            page.set_default_timeout(20000)
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.click("#hardware-open")
            page.click("#hw-start")
            page.wait_for_selector("#hw-metrics canvas")
            page.click("#hw-stop")
            page.click("#hw-phases > summary")
            page.click("#hw-periods button >> nth=0")

            def load(selector, data):
                page.set_input_files(selector, dict(name="input.json", mimeType="application/json",
                                                    buffer=data.encode()))

            load("#hw-phase-profile", PROFILE)
            load("#hw-period-1", recording(sample(1, 20, 0)))
            load("#hw-period-2", recording(sample(2, 5)))
            page.fill("#hw-phase-count", "2")
            page.click("#hw-phase-run")
            result = page.locator("#hw-phase-output")
            result.get_by_text("+20.00 pp", exact=True).wait_for()
            assert "-15.00 pp" in result.inner_text()
            assert "1 / 0 / 0" in result.inner_text()
            with page.expect_download() as saved:
                result.get_by_text("Download period reports").click()
            reports = json.loads(saved.value.path().read_bytes())
            assert [r["phase"] for r in reports] == ["baseline", "workload", "recovery"]
            assert reports[1]["free_capacity_counts"]["ram"]["DEFICIT"] == 1
            assert reports[2]["recording"]["stats"]["gpu_percent"]["mean"] is None
            page.set_viewport_size(dict(width=375, height=800))
            assert page.eval_on_selector("#hw", "x=>x.clientWidth===x.scrollWidth")
            page.fill("#hw-phase-count", "1")
            assert not result.text_content()
            load("#hw-period-2", recording(sample(1, 20, 0)))
            page.click("#hw-phase-run")
            page.get_by_text("Periods must be separate", exact=False).wait_for()
            assert not result.text_content()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    assert not chain.exists()
