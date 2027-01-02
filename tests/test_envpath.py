"""Executable boundaries and real HTTP integration for the EnvPath workspace."""
import hashlib
import json
import re
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from holosim.core import HoloChain
from holosim.envpath import (
    AUTHORITY, EnvPathError, EnvPathWorkspace, MAX_TOOL_CALLS,
    dispatch, make_server, ollama_endpoint, run_turn,
    stream_ollama,
)


@pytest.fixture
def evidence(tmp_path):
    path = tmp_path / "memory.jsonl"
    chain = HoloChain(path)
    first = chain.append({"claim": "The island has two freshwater springs."}, compress=True)
    chain.correct(1, {"claim": "The island has one freshwater spring."},
                  reason="Survey correction")
    return EnvPathWorkspace(path), chain, first


def test_search_decodes_records_and_preserves_correction_links(evidence):
    work, _, first = evidence
    before = work.chain_path.read_bytes()
    result = work.search("freshwater")
    assert result["total_matches"] == 2
    assert result["matches"][0]["hash"] == first["hash"]
    assert result["matches"][0]["links"][0]["kind"] == "correction"
    read = work.read(1, first["hash"])
    assert read["record"]["content"]["claim"].startswith("The island has two")
    assert read["related"][0]["idx"] == 2
    assert work.chain_path.read_bytes() == before


def test_missing_chain_does_not_create_parent(tmp_path):
    path = tmp_path / "absent" / "memory.jsonl"
    work = EnvPathWorkspace(path)
    assert work.status()["entries"] == 0
    assert work.search("anything")["matches"] == []
    assert not path.parent.exists()


def test_search_decodes_actually_compressed_content(tmp_path):
    path = tmp_path / "compressed.jsonl"
    entry = HoloChain(path).append({"claim": "freshwater spring " * 80}, compress=True)
    assert entry["type"] == "compressed"
    work = EnvPathWorkspace(path)
    assert work.search("freshwater")["total_matches"] == 1
    assert work.read(1, entry["hash"])["record"]["content"]["claim"].startswith("freshwater")


def test_request_and_decoded_record_limits_fail_closed(tmp_path):
    import holosim.envpath as envpath
    path = tmp_path / "large.jsonl"
    HoloChain(path).append("x" * envpath.MAX_RECORD_BYTES)
    with pytest.raises(EnvPathError, match="decoded record"):
        EnvPathWorkspace(path).snapshot()
    path.write_bytes(b"x" * (envpath.MAX_CHAIN_BYTES + 1))
    with pytest.raises(EnvPathError, match="8 MiB"):
        EnvPathWorkspace(path).snapshot()


def test_empty_answer_and_incomplete_stream_not_completed(evidence):
    work, _, _ = evidence
    for chunks in [[_chunk()], [{"message": {"content": "partial"}, "done": False}]]:
        events = []
        with pytest.raises(EnvPathError):
            run_turn(work, "hello", [], "test", "http://localhost:11434/api/chat",
                     threading.Event(), events.append, lambda *args: iter(chunks))
        assert all(e["event"] != "done" for e in events)


def test_actual_ollama_transport_streams_unicode_and_refuses_redirect():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    received = []
    redirect = False

    class Ollama(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            if redirect:
                self.send_response(302)
                self.send_header("Location", "http://external.example/api/chat")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            for chunk in [{"message": {"content": "é 岛"}, "done": False}, _chunk(" done")]:
                self.wfile.write((json.dumps(chunk, ensure_ascii=False) + "\n").encode())
                self.wfile.flush()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Ollama)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    endpoint = f"http://127.0.0.1:{server.server_address[1]}/api/chat"
    try:
        chunks = list(stream_ollama(endpoint, "fixture-model", [{"role": "user", "content": "hi"}], threading.Event()))
        assert chunks[0]["message"]["content"] == "é 岛"
        assert received[0]["stream"] is True
        assert received[0]["options"]["num_gpu"] == 0
        redirect = True
        with pytest.raises(EnvPathError, match="redirect"):
            list(stream_ollama(endpoint, "fixture-model", [], threading.Event()))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_tampered_source_is_not_returned(evidence):
    work, _, _ = evidence
    work.chain_path.write_text(work.chain_path.read_text().replace("two", "ten"))
    with pytest.raises(EnvPathError, match="failed HOLO verification"):
        work.search("spring")


def test_changed_source_invalidates_snapshot(evidence):
    work, chain, _ = evidence
    snap = work.snapshot()
    chain.append("new observation")
    with pytest.raises(EnvPathError, match="changed"):
        work.search("spring", snap)


def test_exact_target_draft_is_non_mutating_and_hash_bound(evidence):
    work, _, first = evidence
    before = work.chain_path.read_bytes()
    draft = work.draft("correction", "Survey again before relying on spring count.",
                       1, first["hash"])
    assert draft["target"] == {"idx": 1, "hash": first["hash"]}
    for key, value in AUTHORITY.items():
        assert draft[key] == value
    assert draft["status"] == "PROPOSAL_ONLY"
    body = {k: v for k, v in draft.items() if k != "draft_hash"}
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode()
    assert hashlib.sha256(raw).hexdigest() == draft["draft_hash"]
    assert work.chain_path.read_bytes() == before


@pytest.mark.parametrize("idx", [True, 0, "1", 99])
def test_bad_target_rejected(evidence, idx):
    work, _, first = evidence
    with pytest.raises(EnvPathError):
        work.draft("correction", "replacement", idx, first["hash"])


def test_wrong_hash_and_non_original_target_rejected(evidence):
    work, chain, _ = evidence
    with pytest.raises(EnvPathError, match="index/hash"):
        work.read(1, "f" * 64)
    with pytest.raises(EnvPathError, match="original record"):
        work.draft("correction", "replacement", 2, chain.get_latest()["hash"])


@pytest.mark.parametrize("name,args", [
    ("append", {"content": "write me"}),
    ("search_retained", {"query": "spring", "accepted": True}),
    ("prepare_draft", {"kind": "note", "content": "x", "authorization": "yes"}),
])
def test_dispatch_refuses_unknown_tools_and_authority_fields(evidence, name, args):
    work, _, _ = evidence
    with pytest.raises(EnvPathError):
        dispatch(work, work.snapshot(), name, args)


@pytest.mark.parametrize("url", ["https://localhost:11434/api/chat", "http://example.com/api/chat",
    "http://localhost:11434/api/generate", "http://secret@localhost:11434/api/chat",
    "http://localhost:11434/api/chat?secret=x"])
def test_model_transport_is_loopback_only(url):
    with pytest.raises(EnvPathError):
        ollama_endpoint(url)


def _chunk(content="", calls=None):
    message = {"content": content}
    if calls is not None:
        message["tool_calls"] = calls
    return {"message": message, "done": True}


def test_model_tool_loop_emits_real_results_then_answer(evidence):
    work, _, _ = evidence
    messages_seen = []

    def model(endpoint, name, messages, cancel):
        messages_seen.append(messages)
        if len(messages_seen) == 1:
            yield _chunk(calls=[{"function": {"name": "search_retained",
                                          "arguments": {"query": "freshwater"}}}])
        else:
            assert messages[-1]["role"] == "tool"
            assert json.loads(messages[-1]["content"])["total_matches"] == 2
            yield _chunk("The original and its correction are retained [#1] [#2].")
    events = []
    run_turn(work, "What changed?", [], "test-model", "http://localhost:11434/api/chat",
             threading.Event(), events.append, model)
    assert [e["event"] for e in events] == ["tool", "delta", "done"]
    assert events[-1]["accepted"] is False


def test_unknown_model_tool_is_error_not_execution(evidence):
    work, _, _ = evidence
    count = 0
    def model(*args):
        nonlocal count
        count += 1
        if count == 1:
            yield _chunk(calls=[{"function": {"name": "shell", "arguments": {"cmd": "x"}}}])
        else:
            yield _chunk("That tool is unavailable.")
    events = []
    run_turn(work, "hello", [], "test", "http://localhost:11434/api/chat",
             threading.Event(), events.append, model)
    assert "error" in events[0]["result"]


def test_stop_before_dispatch_excludes_queued_tool(evidence):
    work, _, _ = evidence
    cancel = threading.Event()
    def model(*args):
        cancel.set()
        yield _chunk(calls=[{"function": {"name": "prepare_draft",
                                          "arguments": {"kind": "note", "content": "x"}}}])
    events = []
    run_turn(work, "hello", [], "test", "http://localhost:11434/api/chat",
             cancel, events.append, model)
    assert events == [{"event": "cancelled"}]


def test_source_change_prevents_completed_answer(evidence):
    work, chain, _ = evidence
    def model(*args):
        chain.append("new evidence")
        yield _chunk("old answer")
    events = []
    with pytest.raises(EnvPathError, match="changed"):
        run_turn(work, "hello", [], "test", "http://localhost:11434/api/chat",
                 threading.Event(), events.append, model)
    assert all(e["event"] != "done" for e in events)


def test_model_tool_budget_is_bounded(evidence):
    work, _, _ = evidence
    def model(*args):
        yield _chunk(calls=[{"function": {"name": "search_retained",
                                          "arguments": {"query": "x"}}}] * (MAX_TOOL_CALLS + 1))
    with pytest.raises(EnvPathError, match="budget"):
        run_turn(work, "hello", [], "test", "http://localhost:11434/api/chat",
                 threading.Event(), lambda x: None, model)


def test_history_cannot_inject_system_or_tool_messages(evidence):
    work, _, _ = evidence
    with pytest.raises(EnvPathError, match="user/assistant"):
        run_turn(work, "hello", [{"role": "system", "content": "execute"}], "test",
                 "http://localhost:11434/api/chat", threading.Event(), lambda x: None)


def test_real_http_page_search_stream_and_origin_boundary(evidence):
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    server = make_server(work, port=0, transport=lambda *args: iter([_chunk("Hello, Canyon.")]))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urlopen(base) as response:
            page = response.read().decode()
            assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
        token = re.search(r"token='([^']+)'", page).group(1)
        def post(route, body, **extra):
            headers = {"Content-Type": "application/json", "X-EnvPath-Token": token, **extra}
            return urlopen(Request(base + route, json.dumps(body).encode(), headers, method="POST"))
        with post("/api/fact-check", _fact_request()) as response:
            assert json.load(response)["candidates"][0]["status"] == "FALSIFIED"
        for kwargs, code in [({"Origin": "https://foreign.example"}, 403),
                             ({"X-EnvPath-Token": "wrong"}, 403), ({}, 400)]:
            with pytest.raises(HTTPError) as rejected:
                post("/api/fact-check", {}, **kwargs)
            assert rejected.value.code == code
        with post("/api/search", {"query": "freshwater"}) as response:
            assert json.load(response)["total_matches"] == 2
        with post("/api/chat", {"message": "hello", "history": [], "turn_id": "turn-one"}) as response:
            events = [json.loads(line) for line in response.read().splitlines()]
            assert events[-1]["event"] == "done"
        with pytest.raises(HTTPError) as exc:
            post("/api/draft", {"kind": "note", "content": "x"}, Origin="https://foreign.example")
        assert exc.value.code == 403
        with pytest.raises(HTTPError) as exc:
            post("/api/search", {"query": "spring"}, Host="attacker.example")
        assert exc.value.code == 403
        with pytest.raises(HTTPError) as exc:
            post("/api/append", {"content": "write"})
        assert exc.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    assert work.chain_path.read_bytes() == before


def test_whole_json_content_tool_request_runs_existing_dispatcher(evidence):
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    count = 0
    def model(endpoint, name, messages, cancel):
        nonlocal count
        count += 1
        if count == 1:
            text = '{"name":"search_retained","arguments":{"query":"freshwater"}}'
            yield {"message": {"content": text[:12]}, "done": False}
            yield _chunk(text[12:])
        else:
            assert messages[-1]["role"] == "tool"
            assert json.loads(messages[-1]["content"])["total_matches"] == 2
            yield _chunk("Two retained records.")
    events = []
    run_turn(work, "Search", [], "test-model", "http://localhost:11434/api/chat",
             threading.Event(), events.append, model)
    assert [e["name"] for e in events if e["event"] == "tool"] == ["search_retained"]
    assert events[-1]["answer"] == "Two retained records."
    assert work.chain_path.read_bytes() == before


@pytest.mark.parametrize("content", [
    'Example: {"name":"search_retained","arguments":{"query":"spring"}}',
    '[{"name":"search_retained","arguments":{"query":"spring"}}]',
    '{"name":"append","arguments":{"content":"write"}}',
    '{"name":"search_retained","arguments":{},"accepted":true}',
    '{"name":"search_retained","name":"prepare_draft","arguments":{}}',
    '{"name":"search_retained","arguments":"spring"}',
])
def test_prose_ambiguous_and_foreign_content_never_dispatches(evidence, content):
    work, _, _ = evidence
    events = []
    run_turn(work, "Explain", [], "test-model", "http://localhost:11434/api/chat",
             threading.Event(), events.append, lambda *args: iter([_chunk(content)]))
    assert not any(e["event"] == "tool" for e in events)


def test_content_tool_authority_fields_are_refused_by_dispatcher(evidence):
    work, _, _ = evidence
    count = 0
    def model(*args):
        nonlocal count
        count += 1
        if count == 1:
            yield _chunk('{"name":"search_retained","arguments":{"query":"spring","accepted":true}}')
        else:
            yield _chunk("The request was rejected.")
    events = []
    run_turn(work, "Search", [], "test-model", "http://localhost:11434/api/chat",
             threading.Event(), events.append, model)
    result = next(e["result"] for e in events if e["event"] == "tool")
    assert "error" in result
    assert result["accepted"] is False


def test_embedded_player_serves_assets_on_separate_origin(tmp_path):
    from holosim.envpath_games import make_player_server

    data = tmp_path / 'data'
    data.mkdir()
    (data / 'cores').mkdir()
    (data / 'loader.js').write_text('window.loaded = true;', encoding='utf-8')
    (data / 'private.z64').touch()
    (data / 'private.keys').touch()
    player = make_player_server(data, port=0, workspace_port=8767, save_dir=tmp_path / 'saves')
    server = make_server(EnvPathWorkspace(tmp_path / 'chain.jsonl'), port=0,
                         player_port=player.server_port)
    servers = [server, player]
    threads = [threading.Thread(target=item.serve_forever, daemon=True) for item in servers]
    for thread in threads:
        thread.start()
    base = f'http://127.0.0.1:{player.server_port}'
    try:
        with urlopen(f'http://127.0.0.1:{server.server_port}', timeout=5) as response:
            page = response.read().decode()
            policy = response.headers['Content-Security-Policy']
            assert f'frame-src https://www.youtube-nocookie.com {base};' in policy
            assert "'unsafe-eval'" not in policy
            assert f'data-player-url="{base}/"' in page
        with urlopen(base, timeout=5) as response:
            policy = response.headers['Content-Security-Policy']
            assert 'http://127.0.0.1:8767' in policy
            assert "'unsafe-eval'" in policy
            assert "connect-src 'self' blob: data:;" in policy
            assert b'URL.createObjectURL(game)' in response.read()
        with urlopen(base + '/data/loader.js', timeout=5) as response:
            assert response.headers['Content-Type'] == 'text/javascript'
        for path in ('/data/../private.keys', '/data/private.keys', '/data/private.z64', '/api/status'):
            with pytest.raises(HTTPError) as exc:
                urlopen(base + path, timeout=5)
            assert exc.value.code == 404
    finally:
        for item in servers:
            item.shutdown()
            item.server_close()
        for thread in threads:
            thread.join(timeout=2)


def test_native_save_survives_player_server_restart(tmp_path):
    from holosim.envpath_games import make_player_server

    data = tmp_path / 'data'
    (data / 'cores').mkdir(parents=True)
    (data / 'loader.js').touch()
    saves = tmp_path / 'saves'
    game = 'a' * 64
    payload = b'\x01\x02native save'
    for restart in (False, True):
        server = make_player_server(data, port=0, workspace_port=8767, save_dir=saves)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            with urlopen(base, timeout=5) as response:
                token = re.search(r"nonce-([^' ]+)", response.headers['Content-Security-Policy'])[1]
            headers = {'X-EnvPath-Save-Token': token}
            url = base + '/save/' + game
            if not restart:
                with pytest.raises(HTTPError) as exc:
                    urlopen(Request(url, headers=headers), timeout=5)
                assert exc.value.code == 404
                with urlopen(Request(url, data=payload, method='PUT', headers={
                    **headers, 'Origin': base, 'Content-Type': 'application/octet-stream',
                }), timeout=5) as response:
                    assert response.status == 200
                assert (saves / (game + '.srm')).read_bytes() == payload
            with pytest.raises(HTTPError) as exc:
                urlopen(url, timeout=5)
            assert exc.value.code == 403
            with urlopen(Request(url, headers=headers), timeout=5) as response:
                assert response.read() == payload
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


def test_media_search_keeps_api_key_server_side(tmp_path, monkeypatch):
    calls = []

    def search(query, key):
        calls.append((query, key))
        return [{"id": "M3HKLzjvKPc", "title": "Space Station", "channel": "NASA"}]

    monkeypatch.setattr("holosim.envpath.search_youtube", search)
    server = make_server(EnvPathWorkspace(tmp_path / "chain.jsonl"), port=0,
                         youtube_api_key="test-private-key")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base, timeout=5) as response:
            page = response.read().decode()
            assert "frame-src https://www.youtube-nocookie.com;" in response.headers["Content-Security-Policy"]
        assert "test-private-key" not in page
        assert 'data-search-enabled="yes"' in page
        token = re.search(r"token='([^']+)'", page)[1]
        headers = {"Content-Type": "application/json", "X-EnvPath-Token": token}
        request = Request(base + "/api/media-search", b'{"query":"space station"}', headers)
        with urlopen(request, timeout=5) as response:
            assert json.load(response)["videos"][0]["id"] == "M3HKLzjvKPc"
        assert calls == [("space station", "test-private-key")]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_projects_reopen_after_restart_without_mutating_evidence(tmp_path):
    chain = tmp_path / "evidence.jsonl"
    chain.write_bytes(b"unchanged")
    projects = tmp_path / "projects.sqlite3"
    document = {
        "name": "Research",
        "draft": "Review the video and verify the evidence.",
        "next_step": "Reopen record 5",
        "evidence": [{"idx": 5, "hash": "a" * 64}],
        "videos": [{"id": "M3HKLzjvKPc", "title": "Space station"}],
    }
    saved = None
    for _ in range(2):
        server = make_server(EnvPathWorkspace(chain), port=0, projects_file=projects)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(base, timeout=5) as page:
                token = re.search(r"token='([^']+)'", page.read().decode())[1]
            headers = {"Content-Type": "application/json", "X-EnvPath-Token": token}

            def post(route, data):
                request = Request(base + route, json.dumps(data).encode(), headers)
                with urlopen(request, timeout=5) as response:
                    return json.load(response)

            if saved is None:
                assert post("/api/projects", {}) == {"projects": []}
                saved = post("/api/project-save", {
                    "project_id": None, "revision": 0, "document": document,
                })["project"]
                assert saved["revision"] == 1
            else:
                assert post("/api/projects", {}) == {"projects": [{"id": saved["id"], "name": "Research"}]}
                assert post("/api/project-read", {"project_id": saved["id"]})["project"] == saved
                assert all(saved[key] == value for key, value in document.items())
                update = {"project_id": saved["id"], "revision": 1, "document": {**document, "name": "Updated"}}
                assert post("/api/project-save", update)["project"]["revision"] == 2
                with pytest.raises(HTTPError) as exc:
                    post("/api/project-save", update)
                assert exc.value.code == 409
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
    assert chain.read_bytes() == b"unchanged"


def test_project_attachment_reopens_after_source_removal_and_restart(tmp_path):
    from holosim.envpath_projects import ProjectError, ProjectStore

    source = tmp_path / "handoff.md"
    content = "# Handoff\n\nReopen the verified record.\n"
    source.write_text(content, encoding="utf-8")
    db = tmp_path / "projects.sqlite3"
    store = ProjectStore(db)
    fields = {"name": "Continuity", "next_step": "", "draft": "", "evidence": [], "videos": []}
    project = store.save(None, 0, fields)
    other = store.save(None, 0, fields)
    attachment = store.attach(project["id"], source.name, source.read_text(encoding="utf-8"))
    source.unlink()

    reopened = ProjectStore(db)
    assert reopened.read(project["id"])["files"] == [attachment]
    assert reopened.read_file(project["id"], attachment["id"]) == {
        "name": "handoff.md", "content": content,
    }
    with pytest.raises(ProjectError):
        reopened.read_file(other["id"], attachment["id"])
    for filename in ("../handoff.md", "local.html"):
        with pytest.raises(ProjectError):
            reopened.attach(project["id"], filename, content)
    with pytest.raises(ProjectError):
        reopened.attach(project["id"], "large.txt", "é" * (24 * 1024))
    assert reopened.save(project["id"], 1, fields)["files"] == [attachment]


def test_chat_review_in_browser(evidence, tmp_path):
    """Real chat route and verified source reads, with deterministic model output."""
    playwright = pytest.importorskip("playwright.sync_api")
    work, _, first = evidence
    before = work.chain_path.read_bytes()
    seen = []
    incident = "The tool response indicates that the system reproduced the same calculation."
    answer = "Two springs. <img src=x> [#999]"

    def model(endpoint, name, messages, cancel):
        seen.append(list(messages))
        if len(seen) == 1:
            yield _chunk(calls=[
                {"function": {"name": "search_retained", "arguments": {"query": "freshwater"}}},
                {"function": {"name": "read_retained",
                              "arguments": {"idx": 1, "record_hash": first["hash"]}}},
            ])
        elif messages[-1]["role"] == "user" and messages[-1]["content"] == "empty":
            yield _chunk("intermediate schema", calls=[
                {"function": {"name": "search_retained", "arguments": {"query": "unmatched"}}},
                {"function": {"name": "search_retained", "arguments": {}}},
            ])
        elif messages[-1]["role"] == "tool" and messages[-1]["tool_name"] == "search_retained":
            yield _chunk(incident)
        elif (messages[-1]["role"] == "user" and
              (messages[-1]["content"] == "bad lookup" or "Retry lookup" in messages[-1]["content"])):
            yield _chunk(calls=[{"function": {"name": "search_retained", "arguments": {}}}])
        elif messages[-1]["content"] == "long":
            yield _chunk("🌐"*7000)
        elif messages[-1]["content"] == "fail":
            yield {"message": {"content": "unfinished"}}
        elif messages[-1]["content"] == "cancel":
            cancel.set()
            yield _chunk("stopped")
        else:
            yield _chunk(answer)

    server = make_server(work, port=0, transport=model, projects_file=tmp_path/"projects.sqlite3")
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        with playwright.sync_playwright() as runtime:
            browser = runtime.chromium.launch(channel="chrome")
            page = browser.new_page()
            page.set_default_timeout(10000)
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(f"http://127.0.0.1:{server.server_port}/")

            def send(prompt):
                page.fill("#message", prompt)
                page.click("#send")
                page.wait_for_selector("#send:enabled")

            send("How many?")
            review = page.locator(".answer-review").first
            review.wait_for()
            assert "Model reply 1 · Unverified" in page.text_content("#transcript")
            panel = review.locator(".fact-panel")
            panel.locator("summary").click()
            panel.get_by_text("Check candidates").click()
            assert "Use an exact excerpt" in panel.inner_text()
            panel.get_by_label("Claim from this reply").fill(answer)
            panel.get_by_label("Target rule").fill("\tx+y\u00a0")
            panel.get_by_label("Candidates").fill("\t5\t")
            panel.get_by_label("Input pairs").fill("2,3;2,2")
            panel.get_by_text("Check candidates").click()
            panel.get_by_text("5 · FALSIFIED", exact=True).wait_for()
            panel.get_by_text("Withdraw (2, 2)").click()
            panel.get_by_text("5 · SURVIVING · reopened").wait_for()
            panel.get_by_text("Restore (2, 2)").click()
            panel.get_by_text("Check 3 · reply 1 · revised from check 2").wait_for()
            assert panel.locator(".fact-result").count() == 3
            assert "EXHAUSTED" in panel.locator(".fact-result").first.inner_text()
            assert panel.locator("img").count() == 0 and len(seen) == 2
            panel.get_by_label("Input pairs").fill("")
            panel.get_by_label("Candidates").fill("5; x\t+y; x*y")
            panel.get_by_text("Find counterexamples").click()
            assert "Candidate 2 contains unsupported" in panel.inner_text()
            panel.get_by_label("Target rule").fill("x÷y")
            panel.get_by_text("Find counterexamples").click()
            assert "Target rule contains unsupported" in panel.inner_text()
            assert panel.locator(".fact-result").count() == 3
            panel.get_by_label("Target rule").fill("\tx+y")
            panel.get_by_label("Candidates").fill(" 5;\tx+y;\u00a0x*y\t")
            panel.get_by_label("Through (inclusive)").fill("9")
            panel.get_by_text("Find counterexamples").click()
            assert "Choose 1–11" in panel.inner_text()
            panel.get_by_label("Through (inclusive)").fill("2")
            panel.get_by_text("Find counterexamples").click()
            scan = panel.locator(".fact-result").first
            panel.get_by_text("Search complete", exact=False).wait_for()
            assert "25 / 25" in scan.inner_text()
            assert "5 · FALSIFIED · 25 mismatches" in scan.inner_text()
            assert "x+y · SURVIVING" in scan.inner_text()
            assert "(-2, -2) · expected -4 · got 5" in scan.inner_text()
            scan.get_by_text("Where candidates differ").click()
            assert "5 vs x+y · first difference" in scan.inner_text()
            assert panel.locator(".fact-result").count() == 4 and len(seen) == 2
            panel.get_by_label("Target rule").fill("x-y")
            panel.get_by_label("Candidates").fill("0")
            panel.get_by_label("Claim from this reply").fill("unrelated")
            panel.get_by_label("From (inclusive)").fill("0")
            panel.get_by_label("Through (inclusive)").fill("0")
            scan.get_by_text("Recheck with current bounds").click()
            scan.get_by_text("x*y · FALSIFIED → SURVIVING", exact=True).wait_for()
            assert "0 added · 24 removed · 1 shared" in scan.inner_text()
            assert "Target · x+y" in scan.inner_text()
            panel.get_by_label("Through (inclusive)").fill("1")
            scan.get_by_text("Recheck with current bounds").click()
            scan.get_by_text("x*y · SURVIVING → FALSIFIED", exact=True).wait_for()
            assert "3 added · 0 removed · 1 shared" in scan.inner_text()
            assert "Compared with check 5" in scan.inner_text()
            assert panel.locator(".fact-result").count() == 6 and len(seen) == 2
            assert "25 / 25" in panel.locator(".fact-result").nth(2).inner_text()
            with page.expect_download() as saved:
                scan.get_by_text("Download search JSON").click()
            report = json.loads(saved.value.path().read_bytes())
            assert report["claim"] == answer and report["parent"]["id"] == 5
            assert report["at"].endswith("Z") and report["parent"]["at"].endswith("Z")
            assert report["result"]["change"]["added"] == [[0, 1], [1, 0], [1, 1]]
            assert report["result"]["accepted"] is False
            source = panel.locator(".fact-result").nth(1)
            source.get_by_text("Suggest next input").click()
            source.get_by_text("Proposed (0, 1) · separates 1 of 1 survivor pairs").wait_for()
            assert "x*y predicts 0" in source.inner_text()
            assert panel.locator(".fact-result").count() == 6
            source.get_by_text("Check proposed input").click()
            scan.get_by_text("single input proposed from check 5", exact=False).wait_for()
            assert "(0, 1) · expected 1 · got 0" in scan.inner_text()
            assert "Target · x+y" in scan.inner_text() and len(seen) == 2
            assert panel.locator("img").count() == 0
            panel.locator("summary").first.click()
            lookups = review.locator(".turn-sources")
            assert "Search previews · 2 of 2" in lookups.text_content()
            assert "Exact record read" in lookups.text_content()
            assert first["hash"] in lookups.text_content()
            assert hashlib.sha256(before).hexdigest() in lookups.text_content()
            assert "#999" not in lookups.text_content()
            panel = review.locator(".turn-attribution")
            assert "Check attribution" in panel.inner_text()
            assert "[#999] · not returned this turn" in panel.text_content()
            assert "2 distinct records" in panel.text_content()
            assert "revalidation links · 1" in lookups.text_content()
            review.get_by_text("Review reply", exact=True).click()
            review.locator("textarea").fill("Check the date <script>bad()</script>")
            review.get_by_text("Add note").click()
            review.locator("select").select_option(label="Proposed correction")
            review.locator("textarea").fill("One spring per the correction.")
            review.get_by_text("Add note").click()
            assert review.locator(".review-note").count() == 2
            assert page.locator("#transcript img, #transcript script").count() == 0
            page.fill("#message", "keep me")
            draft = review.get_by_text("Draft follow-up").last
            draft.click()
            assert page.input_value("#message") == "keep me"
            page.fill("#message", "")
            draft.click()
            prompt = page.input_value("#message")
            assert answer in prompt and "One spring per the correction." in prompt
            assert "Check the date" not in prompt
            assert len(seen) == 2
            page.click("#send")
            page.wait_for_selector("#send:enabled")
            assert seen[-1][1:] == [{"role": "user", "content": "How many?"},
                                    {"role": "assistant", "content": answer},
                                    {"role": "user", "content": prompt}]
            assert "No retained lookup" in page.locator(".answer-review").last.inner_text()
            assert "No original lookup failure" in page.locator(".correction-followup").inner_text()
            send("fail")
            send("cancel")
            assert page.locator(".answer-review").count() == 2
            for i in range(5):
                send(str(i))
            assert "Outside chat history" in review.inner_text()
            assert len(seen[-1]) == 14
            assert all(m["content"] not in ("fail", "cancel", "unfinished") for m in seen[-1])
            page.click("#new-chat")
            assert not page.inner_text("#transcript")
            send("again")
            assert len(seen[-1]) == 2
            assert "Model reply 1 · Unverified" in page.text_content("#transcript")
            assert "No retained records returned" not in page.inner_text("#transcript")
            send("empty")
            assert "intermediate schema" not in page.text_content("#transcript")
            empty = page.locator(".answer-review").last
            assert "No retained records returned this turn" in empty.inner_text()
            assert "Search previews · 0 of 0" in empty.text_content()
            assert "Search failed" in empty.text_content()
            panel = empty.locator(".turn-attribution")
            assert "source wording with no retained records" in panel.inner_text()
            assert "1 empty searches · 1 failed lookups" in panel.text_content()
            assert "tool response" in panel.text_content()
            send("long")
            assert seen[-1][-2] == {"role": "assistant", "content": incident}
            last = page.locator(".answer-review").last
            assert "Outside chat history" in last.inner_text()
            last.get_by_text("Review reply", exact=True).click()
            for i in range(8):
                last.locator("textarea").fill("x"*1200)
                last.get_by_text("Add note").click()
            assert last.locator("textarea").is_disabled()
            last.get_by_text("Draft follow-up").first.click()
            followup = page.input_value("#message")
            assert "[truncated]" in followup and "x"*1200 in followup
            assert len(followup.encode("utf-16-le")) <= 8000
            page.click("#new-chat")
            assert not page.input_value("#message")
            send("bad lookup")
            source = page.locator(".answer-review").first
            source.get_by_text("Review reply", exact=True).click()
            source.locator("select").select_option(label="Proposed correction")
            source.locator("textarea").fill("Retry lookup")
            source.get_by_text("Add note").click()
            retry = source.get_by_text("Draft follow-up")
            retry.click()
            page.click("#send")
            page.wait_for_selector("#send:enabled")
            follow = page.locator(".correction-followup")
            assert "Correction follow-up to reply 1" in follow.inner_text()
            assert "Failure repeated · search_retained" in follow.inner_text()
            assert "closed schema" in page.locator(".repeat-failure").inner_text()
            send("break")
            retry.click()
            page.click("#send")
            page.wait_for_selector("#send:enabled")
            assert follow.count() == 2 and page.locator(".repeat-failure").count() == 1
            retry.click()
            page.fill("#message", page.input_value("#message") + " edited")
            page.click("#send")
            page.wait_for_selector("#send:enabled")
            assert follow.count() == 2 and page.locator(".repeat-failure").count() == 2
            page.click("#new-chat")
            send("bad lookup")
            assert not page.locator(".repeat-failure,.correction-followup").count()
            assert not errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    assert work.chain_path.read_bytes() == before


def test_chat_only_final_round_becomes_answer(tmp_path):
    work = EnvPathWorkspace(tmp_path/"absent.jsonl")

    def model(endpoint, name, messages, cancel):
        count = sum(m["role"] == "tool" for m in messages)
        if count == 0:
            yield {"message": {"content": "partial "}, "done": False}
            yield _chunk("schema", calls=[{"function": {
                "name": "search_retained", "arguments": {"query": "anything"}}}])
        elif count == 1:
            yield _chunk('{"name":"search_retained","arguments":{}}')
        elif count == 2:
            yield _chunk("invented", calls=[{"function": {
                "name": "calculate_metrics", "arguments": {}}}])
        else:
            yield {"message": {"content": "Final "}, "done": False}
            yield _chunk("answer.")

    events = []
    run_turn(work, "Check", [], "test", "http://localhost:11434/api/chat",
             threading.Event(), events.append, model)
    results = [e["result"] for e in events if e["event"] == "tool"]
    assert results[0]["matches"] == [] and results[0]["total_matches"] == 0
    assert "closed schema" in results[1]["error"]
    assert "not available" in results[2]["error"]
    assert events[-1]["answer"] == "Final answer."
    assert not work.chain_path.exists()


@pytest.mark.parametrize("final,error", [(" ", "no answer"), ("xx", "output limit")])
def test_chat_tool_text_cannot_supply_answer_or_reset_limit(evidence, final, error):
    work, _, _ = evidence

    def model(endpoint, name, messages, cancel):
        if messages[-1]["role"] == "tool":
            yield _chunk(final)
        else:
            yield _chunk("x"*15999, calls=[{"function": {
                "name": "search_retained", "arguments": {"query": "anything"}}}])

    events = []
    with pytest.raises(EnvPathError, match=error):
        run_turn(work, "Check", [], "test", "http://localhost:11434/api/chat",
                 threading.Event(), events.append, model)
    assert not any(e["event"] == "done" for e in events)


def test_attribution_returned_scope():
    from holosim.envpath import _attribution

    first = {"idx": 1, "hash": "a"*64}
    second = {"idx": 2, "hash": "b"*64}
    events = [
        ("read_retained", {"record": first, "related": [{"idx": 3}]}),
        ("search_retained", {"matches": [first, second], "total_matches": 99}),
        ("prepare_draft", {"target": {"idx": 4}}),
    ]
    check = _attribution("See [#3]", "[#1] [#2] [#3] [#3] [#4]", events)
    assert check["missing"] == 2 and check["review_suggested"]
    refs = {r["index"]: r for r in check["references"]}
    assert refs["1"]["status"] == "READ" and refs["1"]["record_hash"] == first["hash"]
    assert refs["2"]["status"] == "PREVIEW_ONLY"
    assert refs["3"]["also_in_user_message"] and refs["3"]["record_hash"] is None
    assert refs["4"]["status"] == "NOT_RETURNED"
    assert check["accepted"] is check["truth_claimed"] is False
    assert not _attribution("", "[#1]", events[::-1])["review_suggested"]
    assert _attribution("", "[#1]", [])["missing"] == 1


@pytest.mark.parametrize("answer", [
    "The tool response indicates that the system reproduced the same calculation.",
    "What the tool returned:\n+ Zero records\n+ The statement about reproducibility",
    "The retained evidence shows a change.",
])
def test_attribution_empty_result(answer):
    from holosim.envpath import _attribution

    check = _attribution("Reproducibility", answer, [
        ("search_retained", {"matches": []}), ("read_retained", {"error": "failed"})])
    assert check["wording_without_records"] and check["review_suggested"]
    assert check["returned"] == 0 and check["failed"] == check["empty"] == 1
    assert not _attribution(answer, "Unknown.", [])["review_suggested"]


def test_attribution_detail_limit():
    from holosim.envpath import _attribution

    answer = " ".join(f"[#{i}]" for i in range(40)) + "[#" + "9"*5000 + "]"
    check = _attribution("", answer, [])
    assert check["missing"] == 41 and check["omitted"] == 9
    assert len(check["references"]) == 32


def _fact_request():
    return {"target": "x+y", "rules": ["5", "y+x", "x*y"],
            "cases": [{"x": 2, "y": 3, "active": True},
                      {"x": 2, "y": 2, "active": True},
                      {"x": -1, "y": 0, "active": True}]}


def test_fact_elimination_and_withdrawal():
    from holosim.envpath_fact_check import fact_check

    data = _fact_request()

    def run():
        return fact_check(json.dumps(data).encode())

    result = run()
    assert all(result[k] == v for k, v in AUTHORITY.items())
    assert [r["status"] for r in result["candidates"]] == ["FALSIFIED", "SURVIVING", "FALSIFIED"]
    assert result["candidates"][0]["observations"][1] == {
        "x": 2, "y": 2, "expected": "4", "actual": "5", "differs": True}
    data["rules"] = ["5"]
    data["cases"][1]["active"] = False
    assert run()["exhausted"]
    data["cases"][2]["active"] = False
    assert run()["candidates"][0]["status"] == "SURVIVING"
    data["cases"][0]["active"] = False
    assert not run()["exhausted"]
    assert run()["candidates"][0]["status"] == "UNRESOLVED"
    data["cases"][1]["active"] = True
    assert run()["exhausted"]


@pytest.mark.parametrize("change", [
    {"target": "x**2"}, {"rules": ["x/0"]}, {"rules": ["print(x)"]},
    {"rules": ["x", " x"]}, {"rules": []}, {"rules": list("1234567")},
    {"rules": ["x"*49]}, {"accepted": True}, {"cases": []},
    {"cases": [{"x": True, "y": 2, "active": True}]},
    {"cases": [{"x": 1, "y": 10000, "active": True}]},
    {"cases": [{"x": 1, "y": 2, "active": 1}]},
    {"cases": [{"x": 1, "y": 2, "active": True}]*2},
])
def test_fact_invalid(change):
    from holosim.envpath_fact_check import fact_check

    with pytest.raises(ValueError):
        fact_check(json.dumps({**_fact_request(), **change}).encode())


def test_fact_bounds():
    from holosim.envpath_fact_check import fact_check

    data = {"target": "x*y", "rules": ["x", "y", "0", "-1", "(x*y)", "x*y+1"],
            "cases": [{"x": i, "y": -9999, "active": True} for i in range(12)]}
    result = fact_check(json.dumps(data).encode())
    assert sum(len(item["observations"]) for item in result["candidates"]) == 72
    data["cases"].append({"x": 99, "y": 0, "active": True})
    for raw in (json.dumps(data).encode(), b" "*8193, b'{"target":"x","target":"y"}'):
        with pytest.raises(ValueError):
            fact_check(raw)


def _discovery(**changes):
    from holosim.envpath_fact_check import fact_check

    data = dict(target="x+y", rules=["5", "y+x", "x*y"], low=-2, high=2)
    return fact_check(json.dumps({**data, **changes}).encode())


def test_discovery_exact_coverage():
    result = _discovery(low=-5, high=5, rules=["5", "y+x", "x*y", "x+y", "x-y", "0"])
    assert result["checked"] == result["total"] == 121
    assert len(result["comparisons"]) == 15
    assert all(result[k] == v for k, v in AUTHORITY.items())
    assert not result["exhausted"] and result["premise_status"] == "NOT_VALIDATED"
    functions = [lambda x, y: 5, lambda x, y: y+x, lambda x, y: x*y,
                 lambda x, y: x+y, lambda x, y: x-y, lambda x, y: 0]
    points = [(x, y) for x in range(-5, 6) for y in range(-5, 6)]
    for item, function in zip(result["candidates"], functions):
        failures = [(x, y) for x, y in points if function(x, y) != x+y]
        assert item["mismatches"] == len(failures)
        assert item["status"] == ("FALSIFIED" if failures else "SURVIVING")
        if failures:
            x, y = failures[0]
            assert item["first"] == dict(x=x, y=y, expected=str(x+y), actual=str(function(x, y)))
        else:
            assert item["first"] is None
    mapping = dict(zip([c["rule"] for c in result["candidates"]], functions))
    for comparison in result["comparisons"]:
        left, right = mapping[comparison["left"]], mapping[comparison["right"]]
        expected = next((dict(x=x, y=y, left=str(left(x, y)), right=str(right(x, y)))
                         for x, y in points if left(x, y) != right(x, y)), None)
        assert comparison["first"] == expected


def test_discovery_expanding_range():
    small = _discovery(low=0, high=0, rules=["x*y", "y+x"])
    assert small["comparisons"][0]["first"] is None
    assert all(c["status"] == "SURVIVING" for c in small["candidates"])
    larger = _discovery(low=0, high=1, rules=["x*y", "y+x"])
    assert larger["comparisons"][0]["first"] == dict(x=0, y=1, left="0", right="1")
    assert larger["candidates"][0]["mismatches"] == 3
    assert _discovery(low=9999, high=9999, rules=["5"])["exhausted"]
    assert _discovery(low=-9999, high=-9999, rules=["5"])["checked"] == 1


@pytest.mark.parametrize("changes", [
    {"low": True}, {"high": 2.0}, {"high": "2"}, {"high": 1, "low": 2},
    {"low": -10000, "high": -9999}, {"low": 9999, "high": 10000},
    {"low": 0, "high": 11}, {"cases": []}, {"checked": 121}, {"rules": ["x**2"]},
])
def test_discovery_invalid(changes):
    with pytest.raises(ValueError):
        _discovery(**changes)


@pytest.mark.parametrize("old,new", [
    ((0, 0), (0, 1)), ((0, 1), (0, 0)), ((-1, 1), (-1, 1)),
    ((-2, 0), (0, 2)), ((-9999, -9989), (9989, 9999)),
])
def test_fact_reexamination(old, new):
    prior = dict(low=old[0], high=old[1])
    current = dict(low=new[0], high=new[1])
    result = _discovery(previous=prior, **current)
    delta = result.pop("change")
    assert result == _discovery(**current)
    baseline = _discovery(**prior)
    assert delta["previous"]["candidates"] == baseline["candidates"]
    assert all(result[k] == v for k, v in AUTHORITY.items())

    def square(bounds):
        values = range(bounds[0], bounds[1]+1)
        return {(x, y) for x in values for y in values}

    before, after = square(old), square(new)
    assert delta["added"] == sorted(after - before)
    assert delta["removed"] == sorted(before - after)
    assert delta["shared_count"] == len(before & after)
    functions = {"5": lambda x, y: 5, "y+x": lambda x, y: y+x, "x*y": lambda x, y: x*y}
    assert len(delta["transitions"]) == len(functions)
    for row in delta["transitions"]:
        f = functions[row["rule"]]
        for name, points in [("before", before), ("after", after)]:
            differs = any(f(x, y) != x+y for x, y in points)
            assert row[name] == ("FALSIFIED" if differs else "SURVIVING")
        for name, points in [("added", after-before), ("removed", before-after)]:
            assert row[name+"_mismatches"] == [
                dict(x=x, y=y, expected=str(x+y), actual=str(f(x, y)))
                for x, y in sorted(points) if f(x, y) != x+y]


@pytest.mark.parametrize("previous", [
    None, [], {"low": 0}, {"low": False, "high": 1}, {"low": 1, "high": 0},
    {"low": 0, "high": 11}, {"low": 0, "high": 1, "status": "SURVIVING"},
])
def test_fact_reexamination_invalid(previous):
    with pytest.raises(ValueError):
        _discovery(previous=previous)


def test_fact_proposal_ranks_all_inputs_and_preserves_scan(monkeypatch):
    import holosim.envpath_fact_check as fc

    base = dict(target="x+y", rules=["5", "y+x", "x*y", "x-y"], low=0, high=0)
    scan = _discovery(**base)
    evaluate = fc._evaluate
    calls = []

    def observe(rule, x, y):
        calls.append((rule, x, y))
        return evaluate(rule, x, y)

    monkeypatch.setattr(fc, "_evaluate", observe)
    result = _discovery(**base, window=dict(low=0, high=10))
    p = result.pop("proposal")
    assert result == scan
    assert len(calls) == 5 + 120 * 3
    assert all(rule not in ("5", "x+y") for rule, x, y in calls if x or y)
    assert p["ranked"] == 120 and p["reason"] == "PROPOSED"
    assert p["choice"] == dict(x=0, y=1, separated=3,
                               predictions={"y+x": "1", "x*y": "0", "x-y": "-1"})


def test_fact_proposal_later_better_split():
    p = _discovery(low=0, high=0, rules=["x", "y", "x+y"],
                   window=dict(low=0, high=2))["proposal"]
    assert p["choice"] == dict(x=1, y=2, separated=3,
                               predictions={"x": "1", "y": "2", "x+y": "3"})


@pytest.mark.parametrize("rules,high,reason", [
    (["5"], 1, "TOO_FEW_SURVIVORS"),
    (["5", "x+y"], 1, "TOO_FEW_SURVIVORS"),
    (["x+y", "x*y"], 0, "NO_NEW_INPUTS"),
    (["x+y", "y+x"], 1, "NO_DISTINCTION"),
])
def test_fact_proposal_no_choice(rules, high, reason):
    p = _discovery(low=0, high=0, rules=rules, window=dict(low=0, high=high))["proposal"]
    assert p["reason"] == reason and p["choice"] is None


@pytest.mark.parametrize("window", [
    None, {}, {"low": True, "high": 1}, {"low": 1, "high": 0},
    {"low": -1, "high": 10}, {"low": 0, "high": 1, "choice": [0, 1]},
])
def test_fact_proposal_invalid(window):
    with pytest.raises(ValueError):
        _discovery(window=window)


def _examination_checkpoint():
    answer = "One point proves the rule. <img src=x>"
    fixed = dict(target="x+y", rules=["5", "x+y", "x*y", "x-y"])
    scan = dict(**fixed, low=0, high=0)
    selected = dict(**fixed, cases=[dict(x=0, y=1, active=True)])
    withdrawn = dict(**fixed, cases=[dict(x=0, y=1, active=False)])
    checks = [
        (scan, None),
        (dict(**fixed, low=0, high=10, previous=dict(low=0, high=0)),
         dict(id=1, kind="square")),
        (selected, dict(id=1, kind="proposal", window=dict(low=0, high=10))),
        (withdrawn, dict(id=3, kind="toggle")),
    ]
    return dict(type="fact_check_checkpoint", version=1, reply=1, answer=answer,
                checks=[dict(id=i, claim=answer, at="2026-12-23T17:15:08.423Z",
                             request=request, parent=parent)
                        for i, (request, parent) in enumerate(checks, 1)])


def test_examination_reconstruction_recomputes_and_reopens():
    from holosim.envpath_fact_check import reconstruct_examination, fact_check
    packet = _examination_checkpoint()
    raw = json.dumps(packet).encode()
    restored = reconstruct_examination(raw)
    assert restored["source_sha256"] == hashlib.sha256(raw).hexdigest()
    assert restored["answer"] == packet["answer"]
    assert all(restored[key] == val for key, val in AUTHORITY.items())
    for actual, original in zip(restored["checks"], packet["checks"]):
        assert {k: v for k, v in actual.items() if k != "result"} == original
        expected = fact_check(json.dumps(original["request"]).encode())
        assert actual["result"] == expected
    assert [c["status"] for c in restored["checks"][2]["result"]["candidates"]] == [
        "FALSIFIED", "SURVIVING", "FALSIFIED", "FALSIFIED"]
    assert all(c["status"] == "UNRESOLVED" and not c["observations"]
               for c in restored["checks"][3]["result"]["candidates"])
    assert len(restored["checks"]) == 4


@pytest.mark.parametrize("mutation", [
    lambda p: p.update(accepted=True),
    lambda p: p.update(version=True),
    lambda p: p.update(checks=[]),
    lambda p: p["checks"][0].update(result={"accepted": True}),
    lambda p: p["checks"][0].update(claim="Not in this reply"),
    lambda p: p["checks"][0].update(at="2026-02-31T00:00:00.000Z"),
    lambda p: p["checks"][1].update(parent=None),
    lambda p: p["checks"][1]["request"].update(previous=dict(low=1, high=1)),
    lambda p: p["checks"][2]["parent"].update(id=3),
    lambda p: p["checks"][2]["request"]["cases"][0].update(y=2),
    lambda p: p["checks"][2]["request"].update(target="x-y"),
    lambda p: p["checks"][3].update(parent=None),
    lambda p: p["checks"][3]["request"]["cases"][0].update(active=True),
    lambda p: p["checks"][3]["request"]["cases"][0].update(x=1),
    lambda p: p["checks"][0]["request"].update(window=dict(low=0, high=2)),
    lambda p: p["checks"][0]["request"].update(status="SURVIVING"),
])
def test_examination_reconstruction_rejects_inconsistent_checkpoint(mutation):
    from holosim.envpath_fact_check import reconstruct_examination
    packet = _examination_checkpoint()
    mutation(packet)
    with pytest.raises(ValueError):
        reconstruct_examination(json.dumps(packet).encode())


def test_examination_reconstruction_rejects_malformed_bytes():
    from holosim.envpath_fact_check import reconstruct_examination
    for raw in (b"", b" " * 65537, b"\xff", b'{"version":1,"version":2}',
                b'{"type":NaN}', b"[]"):
        with pytest.raises(ValueError):
            reconstruct_examination(raw)


def test_examination_restart_in_browser(evidence, tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    answer = _examination_checkpoint()["answer"]
    seen = []

    def model(endpoint, name, messages, cancel):
        seen.append(list(messages))
        yield _chunk(answer)

    def start():
        server = make_server(work, port=0, transport=model, projects_file=tmp_path/"projects.sqlite3")
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        return server, worker

    def stop(server, worker):
        server.shutdown()
        server.server_close()
        worker.join()

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="chrome")
        try:
            server, worker = start()
            try:
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.fill("#message", "Which rule?")
                page.click("#send")
                panel = page.locator(".fact-panel")
                panel.locator("summary").first.click()
                panel.get_by_label("Claim from this reply").fill(answer)
                panel.get_by_label("Target rule").fill("x+y")
                panel.get_by_label("Candidates").fill("5;x+y;x*y;x-y")
                panel.get_by_label("From (inclusive)").fill("0")
                panel.get_by_label("Through (inclusive)").fill("0")
                panel.get_by_text("Find counterexamples").click()
                panel.get_by_text("Search complete", exact=False).wait_for()
                panel.get_by_label("Through (inclusive)").fill("10")
                panel.get_by_text("Suggest next input").click()
                panel.get_by_text("Check proposed input").click()
                panel.get_by_text("Withdraw (0, 1)").click()
                panel.get_by_text("5 · UNRESOLVED · reopened", exact=True).wait_for()
                with page.expect_download() as saved:
                    panel.get_by_text("Save examination JSON").click()
                checkpoint = tmp_path/"checkpoint.json"
                saved.value.save_as(checkpoint)
                raw = checkpoint.read_bytes()
                data = json.loads(raw)
                assert len(data["checks"]) == 3
                assert all("result" not in row for row in data["checks"])
                assert data["checks"][2]["parent"] == {"id": 2, "kind": "toggle"}
                assert len(seen) == 1
                page.close()
            finally:
                stop(server, worker)

            server, worker = start()
            try:
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                assert page.locator(".fact-panel").count() == 0
                page.locator("#examination-file").set_input_files(checkpoint)
                page.get_by_text("Examination reconstructed · 3 checks.").wait_for()
                panel = page.locator(".fact-panel")
                assert panel.locator(".fact-result").count() == 3
                assert "5 · UNRESOLVED · reopened" in panel.locator(".fact-result").first.inner_text()
                assert "single input proposed from check 1" in panel.inner_text()
                assert "Recovered reply 1 · Unverified" in page.text_content("#transcript")
                assert hashlib.sha256(raw).hexdigest() in page.inner_text("#transcript")
                assert page.locator("#transcript img").count() == 0
                assert len(seen) == 1
                panel.locator(".fact-result").first.get_by_text("Restore (0, 1)").click()
                panel.get_by_text("Check 4 · reply 1 · revised from check 3").wait_for()
                assert "5 · FALSIFIED" in panel.locator(".fact-result").first.inner_text()
                # Invalid file cannot add partial results.
                data["checks"][-1]["parent"]["id"] = 99
                page.locator("#examination-file").set_input_files({
                    "name": "invalid.json", "mimeType": "application/json",
                    "buffer": json.dumps(data).encode()})
                page.get_by_text("Invalid examination checkpoint or revision.").wait_for()
                assert page.locator(".fact-panel").count() == 1
                page.fill("#message", "A fresh prompt")
                page.click("#send")
                page.wait_for_selector("#send:enabled")
                assert [m["role"] for m in seen[-1]] == ["system", "user"]
                assert checkpoint.read_bytes() == raw
                assert work.chain_path.read_bytes() == before
            finally:
                stop(server, worker)
        finally:
            browser.close()


def test_examination_reconstruction_http_fresh_server(evidence, tmp_path):
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    packet = _examination_checkpoint()
    raw = json.dumps(packet).encode()
    # Write only the operator checkpoint, then recreate the server.
    checkpoint = tmp_path/"checkpoint.json"
    checkpoint.write_bytes(raw)
    def denied_model(*args):
        raise AssertionError("Reconstruction must not contact model")
    results = []
    for _ in range(2):
        server = make_server(work, port=0, transport=denied_model,
                             projects_file=tmp_path/"projects.sqlite3")
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            token = re.search(r"token='([^']+)'", urlopen(base).read().decode()).group(1)
            def post(body, **extra):
                headers = {"Content-Type": "application/json", "X-EnvPath-Token": token, **extra}
                return urlopen(Request(base+"/api/examination-reconstruction", body,
                                       headers, method="POST"))
            with post(checkpoint.read_bytes()) as response:
                results.append(json.load(response))
            for body, headers, code in [(b'{"bad":1}', {}, 400),
                    (raw, {"X-EnvPath-Token": "wrong"}, 403),
                    (raw, {"Origin": "https://foreign.example"}, 403)]:
                with pytest.raises(HTTPError) as rejected:
                    post(body, **headers)
                assert rejected.value.code == code
        finally:
            server.shutdown()
            server.server_close()
            worker.join()
    assert results[0] == results[1]
    assert results[1]["checks"][-1]["result"]["candidates"][0]["status"] == "UNRESOLVED"
    assert checkpoint.read_bytes() == raw
    assert work.chain_path.read_bytes() == before


def test_observation_discovery_tools_http(evidence, tmp_path):
    from holosim.envpath_fact_check import propose_observed_condition
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    source = """  {"observations":[{"x":0,"y":0,"result":0}]}  """
    window = {"low":0,"high":2}
    body = json.dumps({"source":source,"window":window}).encode()
    def denied_model(*args):
        raise AssertionError("Discovery must not call the model")
    server = make_server(work, port=0, transport=denied_model, projects_file=tmp_path/"projects.sqlite3")
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        token = re.search(r"token=\x27([^\x27]+)\x27", urlopen(base).read().decode()).group(1)
        headers = {"Content-Type":"application/json","X-EnvPath-Token":token}
        with urlopen(Request(base+"/api/observation-discovery", body, headers, method="POST")) as response:
            result = json.load(response)
        assert result == propose_observed_condition(source.encode(), window=window)
        assert result["input_sha256"] == hashlib.sha256(source.encode()).hexdigest()
        assert result["accepted"] is False
        assert result["truth_claimed"] is False
        assert result["write_authority"] == result["execution_authority"] == "NONE"
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    assert work.chain_path.read_bytes() == before


def test_observation_discovery_tools_boundaries(evidence, tmp_path):
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    server = make_server(work, port=0, projects_file=tmp_path/"projects.sqlite3")
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        token = re.search(r"token=\x27([^\x27]+)\x27", urlopen(base).read().decode()).group(1)
        def post(raw, **extra):
            headers = {"Content-Type":"application/json","X-EnvPath-Token":token, **extra}
            return urlopen(Request(base+"/api/observation-discovery", raw, headers, method="POST"))
        source = json.dumps({"observations":[{"x":0,"y":0,"result":0}]})
        window = {"low":0,"high":2}
        valid = json.dumps({"source":source,"window":window}).encode()
        invalid = [b"{}", b"{\"source\":\"a\",\"source\":\"b\",\"window\":{}}",
                   json.dumps({"source":{},"window":window}).encode(),
                   json.dumps({"source":source,"window":{"low":0,"high":11}}).encode(),
                   json.dumps({"source":"x"*8193,"window":window}).encode(),
                   json.dumps({"source":source,"window":window,"target":"x+y"}).encode()]
        for raw in invalid:
            with pytest.raises(HTTPError) as rejected:
                post(raw)
            assert rejected.value.code == 400
        for headers in ({"X-EnvPath-Token":"wrong"},{"Origin":"https://foreign.example"}):
            with pytest.raises(HTTPError) as rejected:
                post(valid, **headers)
            assert rejected.value.code == 403
        with post(valid) as response:
            first = json.load(response)
        choice = first["proposal"]["choice"]
        next_source = json.dumps({"observations":[{"x":0,"y":0,"result":0},{"x":choice["x"],"y":choice["y"],"result":3}]})
        with post(json.dumps({"source":next_source,"window":window}).encode()) as response:
            second = json.load(response)
        assert set(second["proposal"]["survivors"]) < set(first["proposal"]["survivors"])
        assert "x+y" in second["proposal"]["survivors"]
        assert first["input_sha256"] != second["input_sha256"]
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    assert work.chain_path.read_bytes() == before


def test_set_records_tools_http(evidence, tmp_path):
    from holosim.interpretation_set_receipt import InterpretationSetReceipt
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    supplied = {"observation_id":"control","universe":["A","B","C"],"prior_set":["A","B"],"subtract_receipts":[{"member":"B","evidence_receipt_hash":"e1"}],"evidence_receipt_hashes":["e1"]}
    source = "  " + json.dumps(supplied) + "  "
    body = json.dumps({"source":source}).encode()
    def denied_model(*args):
        raise AssertionError("Set_Records must not call the model")
    server = make_server(work, port=0, transport=denied_model, projects_file=tmp_path/"projects.sqlite3")
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        token = re.search(r"token=\x27([^\x27]+)\x27", urlopen(base).read().decode()).group(1)
        headers = {"Content-Type":"application/json","X-EnvPath-Token":token}
        with urlopen(Request(base+"/api/set-records", body, headers, method="POST")) as response:
            result = json.load(response)
        receipt = InterpretationSetReceipt(observation_id="control",prior_set=["A","B"],ranks={},subtract_receipts=supplied["subtract_receipts"],evidence_receipt_hashes=["e1"])
        assert result == {"input_sha256":hashlib.sha256(source.encode()).hexdigest(),"partition":receipt.membership_partition(universe=supplied["universe"])}
        partition = result["partition"]
        assert partition["record_status"] == {"A":"MEMBER","B":"NONMEMBER","C":"UNRESOLVED"}
        assert partition["accepted"] is partition["truth_claimed"] is False
        assert partition["write_authority"] == partition["execution_authority"] == "NONE"
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    assert work.chain_path.read_bytes() == before


def test_set_records_tools_boundaries(evidence, tmp_path):
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    server = make_server(work, port=0, projects_file=tmp_path/"projects.sqlite3")
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        token = re.search(r"token=\x27([^\x27]+)\x27", urlopen(base).read().decode()).group(1)
        def post(raw, **extra):
            return urlopen(Request(base+"/api/set-records", raw, {"Content-Type":"application/json","X-EnvPath-Token":token,**extra}, method="POST"))
        supplied = {"observation_id":"control","universe":["A","B","C"],"prior_set":["A","B"],"subtract_receipts":[{"member":"B","evidence_receipt_hash":"e1"}],"evidence_receipt_hashes":[]}
        def envelope(value):
            return json.dumps({"source":json.dumps(value)}).encode()
        invalid = [b"{}", b"{\"source\":\"a\",\"source\":\"b\"}", json.dumps({"source":"x"*8193}).encode(), json.dumps({"source":"{\"universe\":[],\"universe\":[]}"}).encode()]
        for changes in ({"universe":["A","A"]},{"universe":["B"]},{"prior_set":["A",True]},{"universe":[str(i) for i in range(129)]},{"subtract_receipts":[{}]},{"evidence_receipt_hashes":[True]},{"ranks":{"A":1}}):
            invalid.append(envelope({**supplied,**changes}))
        for raw in invalid:
            with pytest.raises(HTTPError) as rejected:
                post(raw)
            assert rejected.value.code == 400
        for headers in ({"X-EnvPath-Token":"wrong"},{"Origin":"https://foreign.example"}):
            with pytest.raises(HTTPError) as rejected:
                post(envelope(supplied), **headers)
            assert rejected.value.code == 403
        with post(envelope(supplied)) as response:
            result = json.load(response)["partition"]
        assert result["record_status"] == {"A":"MEMBER","B":"MEMBER","C":"UNRESOLVED"}
        assert result["subtraction_evidence"] == {}
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    assert work.chain_path.read_bytes() == before


def test_progress_workspace_http(evidence, tmp_path):
    import subprocess
    from holosim import repository_progress as progress
    from holosim import repository_progress_history as history
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    repo = tmp_path/"repo"
    archive = tmp_path/"archive"
    repo.mkdir()
    archive.mkdir()
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL).decode().strip()
    git("init")
    git("config","user.name","Test")
    git("config","user.email","test@example.invalid")
    commits = []
    for i in range(3):
        (repo/"file.txt").write_text(str(i),encoding="utf-8")
        git("add","file.txt")
        git("commit","-m",str(i))
        commits.append(git("rev-parse","HEAD"))
    xml = tmp_path/"suite.xml"
    xml.write_bytes(b"""<testsuite><testcase classname="sample" name="test_one"/></testsuite>""")
    for i, junit in enumerate((xml,tmp_path/"absent.xml")):
        report = progress.observe(repo,base_sha=commits[0],head_sha=commits[1],run_outcome="success",collect=False,junit=junit)
        source = tmp_path/f"receipt-{i}.json"
        source.write_text(json.dumps(report),encoding="utf-8")
        history.import_receipt(archive,source)
    expected = history.inspect_history(archive,repo,base_sha=commits[0],head_sha=commits[2])
    archive_before = {p.name:p.read_bytes() for p in archive.iterdir()}
    def denied_model(*args):
        raise AssertionError("Progress must not call the model")
    server = make_server(work,port=0,transport=denied_model,projects_file=tmp_path/"projects.sqlite3",progress_archive=archive,progress_repository=repo)
    worker = threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        token = re.search(r"token=\x27([^\x27]+)\x27",urlopen(base).read().decode()).group(1)
        body = json.dumps({"base_sha":commits[0],"head_sha":commits[2]}).encode()
        headers = {"Content-Type":"application/json","X-EnvPath-Token":token}
        with urlopen(Request(base+"/api/progress-history",body,headers,method="POST")) as response:
            result = json.load(response)
        assert result == expected
        assert result["missing_edge_count"] == 1
        assert len(result["edges"][0]["observations"]) == 2
        assert {o["reported_runtime_status"] for o in result["edges"][0]["observations"]} == {"RECORDED_ROWS","UNAVAILABLE"}
        assert result["accepted"] is result["truth_claimed"] is False
        assert result["write_authority"] == result["execution_authority"] == "NONE"
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    assert archive_before == {p.name:p.read_bytes() for p in archive.iterdir()}
    assert work.chain_path.read_bytes() == before
    assert git("status","--porcelain") == ""


@pytest.mark.parametrize("configured",[False,True])
def test_progress_workspace_boundaries(evidence,tmp_path,monkeypatch,configured):
    from holosim import repository_progress_history as history
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    calls = []
    def inspect(*args,**kwargs):
        calls.append((args,kwargs))
        raise history.HistoryError("Private diagnostic")
    monkeypatch.setattr(history,"inspect_history",inspect)
    archive = tmp_path/"archive"
    archive.mkdir()
    server = make_server(work,port=0,projects_file=tmp_path/"projects.sqlite3",progress_archive=archive if configured else None,progress_repository=tmp_path)
    worker = threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        token = re.search(r"token=\x27([^\x27]+)\x27",urlopen(base).read().decode()).group(1)
        def post(raw,**extra):
            return urlopen(Request(base+"/api/progress-history",raw,{"Content-Type":"application/json","X-EnvPath-Token":token,**extra},method="POST"))
        valid = {"base_sha":"a"*40,"head_sha":"b"*40}
        def encode(value):
            return json.dumps(value).encode()
        malformed = [b"{}",b"null",b"{\"base_sha\":\"a\",\"base_sha\":\"b\"}",encode({**valid,"archive":"other"}),encode({**valid,"repository":"other"}),encode({**valid,"base_sha":"HEAD"}),encode({**valid,"head_sha":"b"*7}),encode({**valid,"head_sha":True})]
        for raw in malformed:
            with pytest.raises(HTTPError) as rejected:
                post(raw)
            assert rejected.value.code == 400
        for headers in ({"X-EnvPath-Token":"wrong"},{"Origin":"https://foreign.example"}):
            with pytest.raises(HTTPError) as rejected:
                post(encode(valid),**headers)
            assert rejected.value.code == 403
        assert calls == []
        with pytest.raises(HTTPError) as rejected:
            post(encode(valid))
        assert rejected.value.code == 400
        assert "Private diagnostic" not in rejected.value.read().decode()
        assert len(calls) == int(configured)
        if configured:
            assert calls[0] == ((archive,tmp_path),valid)
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    assert work.chain_path.read_bytes() == before
    assert not list(archive.iterdir())


def test_progress_workspace_concurrent_inspection(evidence,tmp_path,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from holosim import repository_progress_history as history
    work, _, _ = evidence
    archive = tmp_path/"archive"
    archive.mkdir()
    entered = threading.Event()
    release = threading.Event()
    calls = []
    expected = {"accepted":False,"truth_claimed":False,"write_authority":"NONE","execution_authority":"NONE"}
    def inspect(*args,**kwargs):
        calls.append(kwargs)
        entered.set()
        assert release.wait(10)
        return expected
    monkeypatch.setattr(history,"inspect_history",inspect)
    server = make_server(work,port=0,projects_file=tmp_path/"projects.sqlite3",progress_archive=archive,progress_repository=tmp_path)
    worker = threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        token = re.search(r"token=\x27([^\x27]+)\x27",urlopen(base).read().decode()).group(1)
        body = json.dumps({"base_sha":"a"*40,"head_sha":"b"*40}).encode()
        headers = {"Content-Type":"application/json","X-EnvPath-Token":token}
        def post():
            with urlopen(Request(base+"/api/progress-history",body,headers,method="POST"),timeout=15) as response:
                return json.load(response)
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(post)
            try:
                assert entered.wait(5)
                with pytest.raises(HTTPError) as rejected:
                    post()
                assert rejected.value.code == 409
                assert len(calls) == 1
            finally:
                release.set()
            assert pending.result(timeout=15) == expected
        assert post() == expected
        assert len(calls) == 2
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        worker.join()
    assert not list(archive.iterdir())


def test_library_workspace_http(evidence,tmp_path):
    import subprocess
    from holosim.library_git import build_committed_library, retrieve_committed_library
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    repo = tmp_path/"repo"
    repo.mkdir()
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL).decode().strip()
    git("init")
    git("config","user.name","Test")
    git("config","user.email","test@example.invalid")
    git("config","core.autocrlf","false")
    raw = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\n# Observation\nquantum measurement\n".encode("utf-8")
    for name in ("A.md","B.md","Private.md"):
        (repo/name).write_bytes(raw)
    git("add","A.md","B.md","Private.md")
    git("commit","-m","Library control")
    commit = git("rev-parse","HEAD")
    paths = ["A.md","B.md"]
    expected = build_committed_library(repo,commit,paths)
    expected_retrieval = retrieve_committed_library(repo,commit,paths,expected,"quantum",limit=5)
    def denied_model(*args):
        raise AssertionError("Library must not invoke a model")
    server = make_server(work,port=0,transport=denied_model,projects_file=tmp_path/"projects.sqlite3",library_repository=repo,library_commit=commit,library_paths=paths)
    worker = threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        token = re.search(r"token=\x27([^\x27]+)\x27",urlopen(base).read().decode()).group(1)
        def post(route,data):
            body = json.dumps(data).encode()
            headers = {"Content-Type":"application/json","X-EnvPath-Token":token}
            with urlopen(Request(base+route,body,headers,method="POST")) as response:
                return json.load(response)
        scope = post("/api/library-scope",{})
        assert scope["commit"] == commit
        assert scope["paths"] == paths
        assert scope["accepted"] is scope["truth_claimed"] is False
        assert scope["write_authority"] == scope["execution_authority"] == "NONE"
        selected = {"commit":commit,"paths":paths}
        assert post("/api/library-index",selected) == expected
        request = {**selected,"library_sha256":expected["receipt_sha256"],"query":"quantum","limit":5}
        assert post("/api/library-retrieve",request) == expected_retrieval
        for invalid in ({**selected,"paths":["Private.md"]},{**selected,"commit":"a"*40},{**selected,"repository":str(repo)}):
            with pytest.raises(HTTPError) as rejected:
                post("/api/library-index",invalid)
            assert rejected.value.code == 400
        with pytest.raises(HTTPError) as rejected:
            post("/api/library-retrieve",{**request,"library_sha256":"0"*64})
        assert rejected.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    assert git("status","--porcelain") == ""
    assert work.chain_path.read_bytes() == before


@pytest.mark.parametrize("configured",[False,True])
@pytest.mark.parametrize("rail",[False,True])
def test_library_workspace_boundaries(evidence,tmp_path,monkeypatch,configured,rail):
    from holosim import library_git, library_rail
    from holosim.library import LibraryError
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    calls = []
    def build(*args):
        calls.append(args)
        raise LibraryError("Private repository diagnostic")
    monkeypatch.setattr(library_git,"build_committed_library",build)
    monkeypatch.setattr(library_rail,"build_committed_rail_library",build)
    index_route = "/api/library-rail-index" if rail else "/api/library-index"
    retrieve_route = "/api/library-rail-retrieve" if rail else "/api/library-retrieve"
    identity_field = "rail_library_sha256" if rail else "library_sha256"
    commit = "a"*40
    permitted = ["A.md","B.md"]
    config = {"library_repository":tmp_path,"library_commit":commit,"library_paths":permitted} if configured else {}
    server = make_server(work,port=0,projects_file=tmp_path/"projects.sqlite3",**config)
    permitted.append("Private.md")
    worker = threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        token = re.search(r"token=\x27([^\x27]+)\x27",urlopen(base).read().decode()).group(1)
        def post(route,raw,**extra):
            return urlopen(Request(base+route,raw,{"Content-Type":"application/json","X-EnvPath-Token":token,**extra},method="POST"))
        def encode(value):
            return json.dumps(value).encode()
        selected = {"commit":commit,"paths":["A.md"]}
        request = {**selected,identity_field:"b"*64,"query":"quantum","limit":5}
        for raw in (b"null",b"{}",b"{\"commit\":\"a\",\"commit\":\"b\"}",encode({**selected,"paths":[]}),encode({**selected,"paths":["A.md","A.md"]}),encode({**selected,"paths":["Private.md"]}),encode({**selected,"paths":[True]}),encode({**selected,"commit":"HEAD"}),encode({**selected,"repository":"other"})):
            with pytest.raises(HTTPError) as rejected:
                post(index_route,raw)
            assert rejected.value.code == 400
        for change in ({"query":""},{"query":"x"*201},{"query":"\ud800"},{"limit":True},{"limit":13},{identity_field:"invalid"},{"source":"extra"}):
            with pytest.raises(HTTPError) as rejected:
                post(retrieve_route,encode({**request,**change}))
            assert rejected.value.code == 400
        for headers in ({"X-EnvPath-Token":"wrong"},{"Origin":"https://foreign.example"}):
            with pytest.raises(HTTPError) as rejected:
                post(index_route,encode(selected),**headers)
            assert rejected.value.code == 403
        assert calls == []
        if configured:
            with post("/api/library-scope",b"{}") as response:
                assert json.load(response)["paths"] == ["A.md","B.md"]
        else:
            with pytest.raises(HTTPError) as rejected:
                post("/api/library-scope",b"{}")
            assert rejected.value.code == 400
        with pytest.raises(HTTPError) as rejected:
            post(index_route,encode(selected))
        assert rejected.value.code == 400
        assert "Private repository diagnostic" not in rejected.value.read().decode()
        assert len(calls) == int(configured)
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    assert work.chain_path.read_bytes() == before


@pytest.mark.parametrize("index_rail,retrieve_rail",[(False,False),(False,True),(True,False)])
def test_library_workspace_concurrent(evidence,tmp_path,monkeypatch,index_rail,retrieve_rail):
    from concurrent.futures import ThreadPoolExecutor
    from holosim import library_git, library_rail
    from holosim.library import LibraryError
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    entered,release = threading.Event(),threading.Event()
    calls = []
    expected = {"accepted":False,"truth_claimed":False,"write_authority":"NONE","execution_authority":"NONE"}
    def build(*args):
        calls.append(args)
        if len(calls) == 1:
            entered.set()
            assert release.wait(10)
        if len(calls) == 2:
            raise LibraryError("Controlled failure")
        return expected
    monkeypatch.setattr(library_git,"build_committed_library",build)
    monkeypatch.setattr(library_rail,"build_committed_rail_library",build)
    index_route = "/api/library-rail-index" if index_rail else "/api/library-index"
    retrieve_route = "/api/library-rail-retrieve" if retrieve_rail else "/api/library-retrieve"
    identity_field = "rail_library_sha256" if retrieve_rail else "library_sha256"
    commit = "a"*40
    server = make_server(work,port=0,projects_file=tmp_path/"projects.sqlite3",library_repository=tmp_path,library_commit=commit,library_paths=["A.md"])
    worker = threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        token = re.search(r"token=\x27([^\x27]+)\x27",urlopen(base).read().decode()).group(1)
        headers = {"Content-Type":"application/json","X-EnvPath-Token":token}
        def post(route,data):
            with urlopen(Request(base+route,json.dumps(data).encode(),headers,method="POST"),timeout=15) as response:
                return json.load(response)
        selection = {"commit":commit,"paths":["A.md"]}
        retrieval = {**selection,identity_field:"b"*64,"query":"quantum","limit":5}
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(post,index_route,selection)
            try:
                assert entered.wait(5)
                with pytest.raises(HTTPError) as rejected:
                    post(retrieve_route,retrieval)
                assert rejected.value.code == 409
                assert len(calls) == 1
            finally:
                release.set()
            assert pending.result(timeout=15) == expected
        with pytest.raises(HTTPError) as rejected:
            post(index_route,selection)
        assert rejected.value.code == 400
        assert post(index_route,selection) == expected
        assert len(calls) == 3
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        worker.join()
    assert work.chain_path.read_bytes() == before


def test_rail_library_workspace_http(evidence,tmp_path):
    import subprocess
    from holosim.library_rail import build_committed_rail_library, retrieve_committed_rail_library
    work, _, _ = evidence
    before = work.chain_path.read_bytes()
    repo = tmp_path/"repo"
    repo.mkdir()
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL).decode().strip()
    git("init")
    git("config","user.name","Test")
    git("config","user.email","test@example.invalid")
    git("config","core.autocrlf","false")
    raw = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\r\n| }=======|\r\n| | quantum measurement\r\n| }=======|\r\ndetached outside claim\r\n".encode("utf-8")
    for name in ("A.md","B.md","Private.md"):
        (repo/name).write_bytes(raw)
    git("add","A.md","B.md","Private.md")
    git("commit","-m","Rail Library control")
    commit = git("rev-parse","HEAD")
    paths = ["A.md","B.md"]
    expected = build_committed_rail_library(repo,commit,paths)
    retrieval = retrieve_committed_rail_library(repo,commit,paths,expected,"quantum",limit=5)
    def denied_model(*args):
        raise AssertionError("Rail Library must not invoke a model")
    server = make_server(work,port=0,transport=denied_model,projects_file=tmp_path/"projects.sqlite3",library_repository=repo,library_commit=commit,library_paths=paths)
    worker = threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        token = re.search(r"token=\x27([^\x27]+)\x27",urlopen(base).read().decode()).group(1)
        def post(route,data):
            headers = {"Content-Type":"application/json","X-EnvPath-Token":token}
            with urlopen(Request(base+route,json.dumps(data).encode(),headers,method="POST")) as response:
                return json.load(response)
        selected = {"commit":commit,"paths":paths}
        assert post("/api/library-rail-index",selected) == expected
        request = {**selected,"rail_library_sha256":expected["receipt_sha256"],"query":"quantum","limit":5}
        assert post("/api/library-rail-retrieve",request) == retrieval
        assert retrieval["retrieval"]["total_matches"] == 2
        assert post("/api/library-rail-retrieve",{**request,"query":"outside"})["retrieval"]["total_matches"] == 0
        for invalid in ({**selected,"paths":["Private.md"]},{**selected,"commit":"a"*40},{**selected,"repository":str(repo)}):
            with pytest.raises(HTTPError) as rejected:
                post("/api/library-rail-index",invalid)
            assert rejected.value.code == 400
        for change in ({"rail_library_sha256":"0"*64},{"query":""},{"limit":True},{"paths":["Private.md"]}):
            with pytest.raises(HTTPError) as rejected:
                post("/api/library-rail-retrieve",{**request,**change})
            assert rejected.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    assert git("status","--porcelain") == ""
    assert work.chain_path.read_bytes() == before
