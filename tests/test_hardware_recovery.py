"""Recovery is a property of reported observations under explicit thresholds."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import threading

import pytest

from holosim.envpath import EnvPathWorkspace, make_server, MAX_REQUEST_BYTES
from holosim.hardware_inventory import _capacity
from holosim.hardware_recording import encode, export_recording
from holosim.hardware_recovery import MAX_BODY, analyze, recovery_request

FLAGS = dict(accepted=False, truth_claimed=False, execution_authority="NONE", write_authority="NONE")


def window(hour, values, offsets=None):
    start = datetime(2026, 1, 1, hour, tzinfo=timezone.utc)
    rows = []
    for i, value in enumerate(values):
        stamp = start + timedelta(seconds=offsets[i] if offsets else i * 5)
        rows.append(encode(dict(
            type="hardware_sample", version=1, check="OBSERVATION_ONLY",
            completed_utc=stamp.isoformat(), cpu_percent=value, gpu_index=0, gpu_percent=None,
            ram=_capacity(10000, 7000), vram=_capacity(None, None),
            working_volume=_capacity(2**63-1, 2**53+1), **FLAGS)))
    return export_recording(rows)["text"]


def request(values, offsets=None):
    return dict(recordings=[window(1, [10]*3), window(2, [20]*3), window(3, values, offsets)],
                tolerance_pp=2, streak=3, spike_pp=10)


def test_timing_and_exit():
    data = request([20, 12, 10, 8, 0])
    result = analyze(**data)
    cpu = result["metrics"]["cpu_percent"]
    assert cpu["status"] == "RETURN_THEN_EXIT"
    assert cpu["return_window"]["seconds_from_first_recovery_sample"] == 15
    assert cpu["return_window"]["first_in_band_utc"].endswith("03:00:05+00:00")
    assert cpu["mean_direction"] == "CLOSER"
    assert cpu["recovery_excursions"] == [dict(index=0, deviation_pp=10),
                                          dict(index=4, deviation_pp=-10)]
    assert result["metrics"]["gpu_percent"]["status"] == "INCONCLUSIVE"
    assert result["metrics"]["ram"]["status"] == "WORKLOAD_MEAN_IN_BAND"
    assert result["metrics"]["ram"]["baseline_mean"] == 30
    assert result["metrics"]["working_volume"]["baseline_mean"] == 0.1
    assert FLAGS.items() <= result.items()
    assert [s["file_sha256"] for s in result["sources"]] == [
        sha256(t.encode()).hexdigest() for t in data["recordings"]]


@pytest.mark.parametrize("values,status,direction", [
    ([10, 10, 10], "RETURN_OBSERVED", "CLOSER"),
    ([10, None, 10, 10], "INCONCLUSIVE", "CLOSER"),
    ([10, 10], "INCONCLUSIVE", "UNKNOWN"),
    ([0, 0, 0], "PERSISTENT_DEVIATION", "SAME_DISTANCE"),
    ([21, 22, 23], "PERSISTENT_DEVIATION", "FARTHER"),
    ([None]*4, "INCONCLUSIVE", "UNKNOWN"),
])
def test_classification(values, status, direction):
    cpu = analyze(**request(values))["metrics"]["cpu_percent"]
    assert (cpu["status"], cpu["mean_direction"]) == (status, direction)


def test_microsecond_break():
    for gap, expected in [(15, []), (15.000001, [1])]:
        out = analyze(**request([10]*3, [0, gap, 20]))
        assert out["sources"][2]["break_before"] == expected
        assert (out["metrics"]["cpu_percent"]["return_window"] is None) == bool(expected)


def test_limits_and_no_file_access(monkeypatch):
    data = request([10]*3)
    data["recordings"] = [window(i, [i]*60) for i in range(3)]
    raw = encode(data).encode()
    assert MAX_REQUEST_BYTES < len(raw) <= MAX_BODY
    monkeypatch.setattr(Path, "open", lambda *a, **k: pytest.fail("unexpected file access"))
    assert recovery_request(raw)["metrics"]["cpu_percent"]["workload_delta_pp"] == 1
    with pytest.raises(ValueError):
        recovery_request(b" "*(MAX_BODY+1))


@pytest.mark.parametrize("edit", [dict(streak=True), dict(streak=1), dict(streak=61),
                                  dict(spike_pp=2), dict(spike_pp=101), dict(tolerance_pp=-1),
                                  dict(tolerance_pp=False), dict(recordings=[]), dict(path="x")])
def test_reject(edit):
    with pytest.raises(ValueError):
        recovery_request(encode({**request([10]*3), **edit}).encode())


def test_order_and_integrity():
    data = request([10]*3)
    a, b, c = data["recordings"]
    for windows in ([b, a, c], [a, b, b], [a, b, c+" "]):
        with pytest.raises(ValueError):
            analyze(**{**data, "recordings": windows})


def test_browser(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    chain = tmp_path/"chain.jsonl"
    server = make_server(EnvPathWorkspace(chain), port=0, projects_file=tmp_path/"projects.sqlite3")
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        with playwright.sync_playwright() as runtime:
            browser = runtime.chromium.launch(channel="chrome")
            page = browser.new_page()
            page.set_default_timeout(15000)
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            endpoint = f"http://127.0.0.1:{server.server_port}/api/hardware-recovery"
            assert page.request.post(endpoint, data={}).status == 403
            token = page.eval_on_selector("script[nonce]", "x=>x.nonce")
            headers = {"X-EnvPath-Token": token, "Origin": "https://example.org"}
            assert page.request.post(endpoint, data={}, headers=headers).status == 403
            page.click("#hardware-open")
            page.click("#hw-phases > summary")
            data = request([20, 12, 10, 8, 0])
            data["recordings"][:2] = [window(1, [10]*60), window(2, [20]*60)]
            for i, text in enumerate(data["recordings"]):
                page.set_input_files(f"#hw-period-{i}", dict(name="input.json",
                                     mimeType="application/json", buffer=text.encode()))
            page.click("#hw-recovery summary")
            page.click("#hw-analyze")
            page.get_by_text("CPU busy · Return then exit").wait_for()
            assert page.locator("#hw-phase-output canvas").count() == 5
            with page.expect_download() as saved:
                page.get_by_text("Download recovery report").click()
            assert json.loads(saved.value.path().read_bytes()) == analyze(**data)
            exported = saved.value.path().read_bytes()
            page.fill("#hw-band", "1")
            page.set_input_files("#hw-replay-file", dict(name="saved.json",
                                 mimeType="application/json", buffer=exported))
            page.click("#hw-replay")
            page.get_by_text("Replay · MATCH", exact=True).wait_for()
            assert sha256(exported).hexdigest() in page.text_content("#hw-phase-output")
            assert "Band ±2 pp" in page.text_content("#hw-phase-output")
            changed = json.loads(exported)
            changed["metrics"]["cpu_percent"]["status"] = "<b>ignored</b>"
            page.set_input_files("#hw-replay-file", dict(name="edited.json",
                                 mimeType="application/json", buffer=encode(changed).encode()))
            assert not page.text_content("#hw-phase-output")
            page.click("#hw-replay")
            page.get_by_text("Replay · MISMATCH", exact=True).wait_for()
            assert "cpu_percent.status" in page.inner_text("#hw-phase-output")
            assert "ignored" not in page.inner_text("#hw-phase-output")
            page.set_viewport_size(dict(width=375, height=800))
            assert page.eval_on_selector("#hw", "x=>x.clientWidth===x.scrollWidth")
            page.fill("#hw-band", "10")
            assert not page.text_content("#hw-phase-output")
            page.click("#hw-analyze")
            assert "must exceed" in page.inner_text("#hw-phase-msg")
            page.click("#hw-sweep")
            page.get_by_text("CPU busy · Varies", exact=True).wait_for()
            assert page.locator("#hw-phase-output .hw-cell").count() == 45
            page.get_by_role("button", name="CPU busy · Run 3 · ±2 pp · Return then exit").click()
            assert "Confirmed +15.00 s" in page.inner_text("#hw-phase-output")
            assert page.eval_on_selector("#hw", "x=>x.clientWidth===x.scrollWidth")
            with page.expect_download() as exported_grid:
                page.get_by_text("Download sensitivity report").click()
            assert json.loads(exported_grid.value.path().read_bytes()) == grid(data["recordings"])
            page.fill("#hw-runs", "3,3")
            assert not page.text_content("#hw-phase-output")
            page.click("#hw-sweep")
            assert "increasing" in page.inner_text("#hw-phase-msg")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    assert not chain.exists()


def replay_request(data, text):
    raw = encode(dict(recordings=data["recordings"], report=text)).encode()
    assert len(raw) <= MAX_BODY
    return recovery_request(raw)


def test_replay_full_windows():
    data = request([None, 20, 0]*20)
    data["recordings"][:2] = [window(1, [10]*60), window(2, [20]*60)]
    text = json.dumps(analyze(**data), indent=2) + "\n"
    result = replay_request(data, text)
    assert result["status"] == "MATCH" and not result["differences"]
    assert result["report_sha256"] == sha256(text.encode()).hexdigest()
    assert list(result["recording_sha256"].values()) == [
        sha256(x.encode()).hexdigest() for x in data["recordings"]]
    assert all(result[k] == v for k, v in FLAGS.items())


def test_replay_differences():
    data = request([10, 10, 10, 25])
    report = analyze(**data)
    report["sources"][1]["timestamps"].reverse()
    cpu = report["metrics"]["cpu_percent"]
    cpu["readings"][2][0] = 11
    cpu["recovery_excursions"].clear()
    cpu["return_window"]["confirmed_utc"] = None
    report["accepted"] = 0
    report["extra"] = True
    result = replay_request(data, encode(report))
    assert result["status"] == "MISMATCH"
    assert set(result["differences"]) == {
        "workload.timestamps", "cpu_percent.readings", "cpu_percent.return_window",
        "cpu_percent.recovery_excursions", "accepted", "report fields"}


def test_replay_changed_recording():
    data = request([10]*3)
    text = encode(analyze(**data))
    data["recordings"][2] = window(3, [30]*3)
    result = replay_request(data, text)
    assert "recovery.file_sha256" in result["differences"]
    assert "cpu_percent.status" in result["differences"]
    data["recordings"][2] += " "
    with pytest.raises(ValueError):
        replay_request(data, text)


@pytest.mark.parametrize("bad", [None, {}, "{}", pytest.param("x"*65537, id="over-64-kib"), '{"a":1,"a":2}', '[NaN]'])
def test_replay_invalid(bad):
    with pytest.raises(ValueError):
        replay_request(request([10]*3), bad)


@pytest.mark.parametrize("edit", [dict(version=True), dict(type="other"), dict(streak=0),
                                  dict(spike_pp=2), dict(tolerance_pp=False)])
def test_replay_settings(edit):
    data = request([10]*3)
    with pytest.raises(ValueError):
        replay_request(data, encode({**analyze(**data), **edit}))


def grid(recordings, **edit):
    data = dict(recordings=recordings, bands_pp=[1, 2, 3], streaks=[2, 3, 4], spike_pp=10)
    return recovery_request(encode({**data, **edit}).encode())


def test_sensitivity_parity(monkeypatch):
    import holosim.hardware_recovery as recovery

    recordings = [window(1, [10]*60), window(2, [13]*60),
                  window(3, [10, None, 10, 12, 10, 24]*10)]
    seen = []
    original = recovery.inspect_recording

    def inspect(text):
        seen.append(text)
        return original(text)

    with monkeypatch.context() as patch:
        patch.setattr(recovery, "inspect_recording", inspect)
        result = grid(recordings, bands_pp=[0, 1.5, 2, 3, 5], streaks=[2, 3, 4, 5, 60])
    assert seen == recordings
    assert result["check"] == "DESCRIPTIVE_ONLY"
    assert all(result[k] == v for k, v in FLAGS.items())
    assert result["metrics"]["gpu_percent"]["summary"] == "ALL_INCONCLUSIVE"
    assert result["metrics"]["ram"]["summary"] == "UNCHANGED"
    assert result["metrics"]["cpu_percent"]["summary"] == "VARIES"
    for i, run in enumerate(result["streaks"]):
        for j, band in enumerate(result["bands_pp"]):
            single = analyze(recordings, band, run, 10)
            assert result["sources"] == single["sources"]
            for key, metric in single["metrics"].items():
                rows = result["metrics"][key]["rows"]
                cell = rows[i][j]
                assert cell["status"] == metric["status"]
                assert cell["excursion_count"] == len(metric["recovery_excursions"])
                assert cell["longest_outside_run"] == metric["longest_outside_run"]
                ret = metric["return_window"]
                assert cell["confirmed_seconds"] == (ret and ret["seconds_from_first_recovery_sample"])
                assert ("band" in cell["changes"]) == bool(j and rows[i][j-1]["status"] != cell["status"])
                assert ("run" in cell["changes"]) == bool(i and rows[i-1][j]["status"] != cell["status"])


def test_sensitivity_gap_and_order():
    data = request([10, 10, 10], [0, 5, 21])
    recordings = data["recordings"]
    result = grid(recordings)
    assert result["sources"][2]["break_before"] == [2]
    rows = result["metrics"]["cpu_percent"]["rows"]
    assert rows[0][0]["status"] == "RETURN_OBSERVED"
    assert rows[1][0]["status"] == "INCONCLUSIVE"
    assert rows[1][0]["changes"] == ["run"]
    with pytest.raises(ValueError):
        grid(recordings[::-1])
    with pytest.raises(ValueError):
        grid([*recordings[:2], recordings[2]+" "])


@pytest.mark.parametrize("edit", [
    dict(bands_pp=[]), dict(bands_pp=[1]), dict(bands_pp=[1, 1.0]),
    dict(bands_pp=[1, 10]), dict(bands_pp=[False, 1]), dict(bands_pp=[2, 1]),
    dict(streaks=[2, 3, 4, 5, 6, 7]), dict(streaks=[2, 3.0]), dict(streaks=[2, 61]),
    dict(streaks=[2, 2]), dict(streaks="23"), dict(spike_pp=True), dict(report="{}"),
])
def test_invalid_sensitivity(edit):
    with pytest.raises(ValueError):
        grid(request([10]*3)["recordings"], **edit)
