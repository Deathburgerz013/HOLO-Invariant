"""Offline dashboard, guarded capture and browser round trip."""

import hashlib
import json
from pathlib import Path
import re
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from holosim import envpath_hardware as hw
from holosim.envpath import EnvPathWorkspace, make_server
from holosim.hardware_inventory import _capacity
from holosim.hardware_mixed_workloads import calculate_mixed

MIB = 1024**2
FLAGS = dict(accepted=False, truth_claimed=False, execution_authority="NONE", write_authority="NONE")


def inventory():
    return dict(type="hardware_inventory", version=1, **FLAGS,
                completed_utc="2026-01-01T00:00:00+00:00", cpu_models=["<b>CPU</b>"],
                physical_cores=6, logical_processors=12, ram=_capacity(16*MIB, 6*MIB),
                working_volume=_capacity(100*MIB, 40*MIB),
                nvidia_smi=[dict(name="GPU", memory=_capacity(8*MIB, 4*MIB))]*2)


def plan():
    text = json.dumps(dict(type="hardware_workload_profile", version=1, **FLAGS,
                           budget=dict(ram_mib=4, gpu_mib=4))) + " \r\n"
    return dict(action="plan", text=json.dumps(inventory()), rows=[dict(text=text, count=3)],
                changes=dict(single_gpu=12))


def request(**values):
    return hw.hardware_request(json.dumps(values).encode())


def test_parity_and_placement(tmp_path, monkeypatch):
    data = plan()
    a, b = tmp_path/"profile", tmp_path/"inventory"
    a.write_bytes(data["rows"][0]["text"].encode())
    b.write_bytes(data["text"].encode())
    expected = calculate_mixed([(a, 3)], b)
    monkeypatch.setattr(Path, "open", lambda *a, **k: pytest.fail("unexpected file access"))
    result = request(**data)
    evidence = json.loads(result["evidence"])
    assert evidence["report"] == expected
    assert expected["total"]["deficit_resources"] == ["single_gpu"]
    assert expected["available"]["deficit_resources"] == ["ram", "single_gpu"]
    assert evidence["hypothetical"]["total"]["status"] == "MEETS"
    assert result["view"]["report"]["required"]["ram_bytes"] == str(12*MIB)
    for obj in (result, evidence, result["view"]):
        assert FLAGS.items() <= obj.items()


@pytest.mark.parametrize("changes", [dict(ram=0), dict(single_gpu=True), dict(working_volume=5),
                                     dict(ram=2**43), dict(cpu=7), [], None])
def test_reject_replacements(changes):
    with pytest.raises(ValueError):
        request(**{**plan(), "changes": changes})


def test_reject_inputs():
    data = plan()
    for edit in (dict(text="C:/inventory.json"), dict(rows=data["rows"]*65),
                 dict(rows=[]), dict(rows=[dict(text=data["rows"][0]["text"], count=False)]),
                 dict(text=json.dumps(dict(inventory(), accepted=True)))):
        with pytest.raises(ValueError):
            request(**{**data, **edit})
    with pytest.raises(ValueError):
        hw.hardware_request(b'{"action":"capture","action":"capture"}')


@pytest.fixture
def local(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(hw, "inventory", lambda: calls.append(1) or inventory())
    chain = tmp_path/"chain.jsonl"
    server = make_server(EnvPathWorkspace(chain), port=0, projects_file=tmp_path/"projects.sqlite3")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    assert not chain.exists()


def test_guard(local):
    url, calls = local
    with urlopen(url, timeout=5) as page:
        token = re.search(r"token='([^']+)'", page.read().decode())[1]

    def post(origin=url, key=token, body=b'{"action":"capture"}'):
        headers = {"Origin": origin, "Content-Type": "application/json", "X-EnvPath-Token": key}
        with urlopen(Request(url+"/api/hardware", body, headers), timeout=5) as response:
            return json.load(response)

    for kwargs in (dict(origin="https://example.org"), dict(key="bad"), dict(body=b'{}')):
        with pytest.raises(HTTPError) as error:
            post(**kwargs)
        assert error.value.code in (400, 403)
    assert not calls
    assert json.loads(post()["text"]) == inventory()
    assert calls == [1]


def test_browser(local):
    playwright = pytest.importorskip("playwright.sync_api")
    url, calls = local
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="chrome")
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(6000)
        page.goto(url)
        page.click("#hardware-open")
        assert not calls
        page.click("#hw-capture")
        page.wait_for_selector("#hw-observed meter")
        assert "<b>CPU</b>" in page.inner_text("#hw-observed")
        assert not page.locator("#hw-observed b").count()
        page.click("#hw-builder summary")
        page.fill("#hw-fields [name=ram_mib]", "4")
        page.fill("#hw-fields [name=gpu_mib]", "4")
        page.click("#hw-form button")
        with page.expect_download() as saved:
            page.click("#hw-rows button:first-of-type")
        path = saved.value.path()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        page.set_input_files("#hw-file", str(path))
        page.locator("#hw-rows input").nth(1).fill("2")
        page.click("#hw-changes >> xpath=.. >> summary")
        page.fill("#hw-changes [name=single_gpu]", "12")
        page.click("#hw-run")
        page.get_by_text("Hypothetical total · MEETS").wait_for()
        assert digest in page.text_content("#hw-json")
        assert "Total · DEFICIT" in page.inner_text("#hw-plan")
        page.set_viewport_size(dict(width=375, height=800))
        assert page.eval_on_selector("#hw", "x=>x.clientWidth===x.scrollWidth")
        page.locator("#hw-rows input").first.fill("2")
        assert not page.text_content("#hw-plan")
        page.click("#hw-close")
        assert calls == [1] and not errors
        browser.close()


def test_sample_lock_and_scope(monkeypatch):
    def sample():
        for operation in ("capture", "sample"):
            with pytest.raises(ValueError, match="already running"):
                request(action=operation)
        raise OSError("probe failed")

    monkeypatch.setattr(hw, "sample", sample)
    with pytest.raises(ValueError):
        request(action="sample", path="file")
    with pytest.raises(OSError):
        request(action="sample")
    monkeypatch.setattr(hw, "inventory", inventory)
    assert json.loads(request(action="capture")["text"]) == inventory()


def test_monitor(local, monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    url, calls = local
    samples = []
    release = threading.Event()
    pending = threading.Event()

    def sample():
        samples.append(1)
        if len(samples) == 2:
            pending.set()
            release.wait(8)
        return dict(completed_utc="2026-12-01T00:00:00+00:00", cpu_percent=0,
                    gpu_percent=None, ram=_capacity(8*MIB, 2*MIB),
                    vram=_capacity(None, None), working_volume=_capacity(16*MIB, 0))

    monkeypatch.setattr(hw, "sample", sample)
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="chrome")
        page = browser.new_page(viewport=dict(width=375, height=800))
        page.set_default_timeout(10000)
        page.goto(url)
        page.click("#hardware-open")
        page.click("#hw-capture")
        page.wait_for_selector("#hw-observed meter")
        original = page.text_content("#hw-json")
        assert not samples
        page.click("#hw-start")
        page.wait_for_selector("#hw-metrics canvas")
        assert page.locator("#hw-metrics strong").all_text_contents() == [
            "0%", "75%", "Unknown", "Unknown", "0%"]
        assert page.eval_on_selector("#hw", "x=>x.clientWidth===x.scrollWidth")
        playwright.expect(page.locator("#hw-live-status")).to_have_text("Monitoring")
        assert pending.wait(10)
        page.click("#hw-stop")
        release.set()
        page.wait_for_selector("#hw-start:enabled")
        assert page.locator("#hw-samples tr").count() == 1
        assert page.text_content("#hw-json") == original
        page.click("#hw-start")
        page.wait_for_selector("#hw-metrics canvas")
        page.keyboard.press("Escape")
        playwright.expect(page.locator("#hw-live-status")).to_have_text("Stopped")
        assert len(samples) == 3 and calls == [1]
        browser.close()
