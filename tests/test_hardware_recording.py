"""Recording integrity and browser comparisons without probing the host."""

from hashlib import sha256
import json
from pathlib import Path
import threading

import pytest

from holosim import envpath_hardware as hw
from holosim.envpath import EnvPathWorkspace, make_server
from holosim.hardware_inventory import _capacity
from holosim.hardware_recording import encode, export_recording, inspect_recording

FLAGS = dict(accepted=False, truth_claimed=False, execution_authority="NONE", write_authority="NONE")


def sample(i=0, cpu=0):
    return dict(type="hardware_sample", version=1, check="OBSERVATION_ONLY",
                completed_utc=f"2026-01-01T12:30:{i:02d}.000001+00:00",
                cpu_percent=cpu, gpu_index=0, gpu_percent=None,
                ram=_capacity(100, 25), vram=_capacity(None, None),
                working_volume=_capacity(2**63-1, 2**53+1), **FLAGS)


def send(**data):
    raw = encode(data).encode()
    assert len(raw) <= 65536
    return hw.hardware_request(raw)


def test_full_window(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail("unexpected host access")

    monkeypatch.setattr(Path, "open", refuse)
    monkeypatch.setattr(hw, "inventory", refuse)
    samples = [sample(i, i) for i in range(60)]
    iterator = iter(samples)
    monkeypatch.setattr(hw, "sample", lambda: next(iterator))
    rows = [send(action="sample")["sample_json"] for _ in samples]
    text = send(action="recording_export", rows=rows)["text"]
    assert json.loads(text)["samples"] == samples
    report = send(action="recording_inspect", text=text)
    assert FLAGS.items() <= report.items()
    assert report["file_sha256"] == sha256(text.encode()).hexdigest()
    assert report["first"] == samples[0]["completed_utc"]
    assert report["last"] == samples[-1]["completed_utc"]
    assert report["count"] == 60


def test_stats():
    rows = [encode(sample(i, n)) for i, n in enumerate((0, None, 20))]
    stats = inspect_recording(export_recording(rows)["text"])["stats"]
    assert stats["cpu_percent"] == dict(known=2, unknown=1, minimum=0, maximum=20,
                                        mean=10, population_sd=10)
    assert stats["gpu_percent"] == dict(known=0, unknown=3, minimum=None, maximum=None,
                                        mean=None, population_sd=None)
    assert stats["ram"]["mean"] == 75
    assert stats["working_volume"]["mean"] == 0.1
    assert stats["vram"]["mean"] is None


@pytest.mark.parametrize("edit", [
    dict(version=True), dict(accepted=0), dict(write_authority="YES"),
    dict(cpu_percent=True), dict(cpu_percent=-1), dict(gpu_percent=101),
    dict(gpu_index=False), dict(check="TRUSTED"), dict(extra=1),
    dict(completed_utc="2026-01-01"), dict(ram=dict(_capacity(10, 2), available_percent=30)),
])
def test_bad_sample(edit):
    with pytest.raises(ValueError):
        export_recording([encode(dict(sample(), **edit))])


def test_rejections():
    a, b = encode(sample()), encode(sample(1))
    for rows in ([], [a]*61, [a, a], [b, a], ["C:/record.json"], [" " * 65537]):
        with pytest.raises(ValueError):
            export_recording(rows)
    text = export_recording([a])["text"]
    for invalid in (text.rstrip(), text.replace('"cpu_percent":0', '"cpu_percent":1'),
                    text.replace("false", "true"), '{"version":1,' + text[1:],
                    "[]", "NaN", " " * 65537):
        with pytest.raises(ValueError):
            inspect_recording(invalid)
    with pytest.raises(ValueError):
        send(action="recording_inspect", text=text, path="ignored")


def test_comparison_browser(tmp_path, monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(hw, "sample", sample)
    chain = tmp_path/"chain.jsonl"
    server = make_server(EnvPathWorkspace(chain), port=0, projects_file=tmp_path/"projects.sqlite3")
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        with playwright.sync_playwright() as runtime:
            browser = runtime.chromium.launch(channel="chrome")
            page = browser.new_page()
            page.set_default_timeout(20000)
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.click("#hardware-open")
            assert page.is_disabled("#hw-export")
            page.click("#hw-start")
            page.wait_for_selector("#hw-metrics canvas")
            page.click("#hw-stop")
            with page.expect_download() as saved:
                page.click("#hw-export")
            raw = saved.value.path().read_bytes()
            assert json.loads(raw)["samples"][0] == sample()
            page.click("#hw-recordings summary")

            def load(slot, data):
                page.set_input_files("#hw-rec-"+slot, dict(name="record.json",
                                     mimeType="application/json", buffer=data))

            load("a", raw)
            page.get_by_text("SHA-256 · "+sha256(raw).hexdigest()).wait_for()
            second = export_recording([encode(sample(cpu=20))])["text"].encode()
            load("b", second)
            page.get_by_text("+20.00 pp").wait_for()
            assert page.locator("#hw-comparison tbody tr").count() == 10
            page.set_viewport_size(dict(width=375, height=800))
            assert page.eval_on_selector("#hw", "x=>x.clientWidth===x.scrollWidth")
            load("b", second+b" ")
            page.get_by_text("Could not verify", exact=False).wait_for()
            assert page.locator("#hw-comparison tbody tr").count() == 5
            assert page.is_disabled("#hw-stop")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    assert not chain.exists()
