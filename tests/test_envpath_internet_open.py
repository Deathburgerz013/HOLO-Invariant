"""Bounded source observations: deterministic transport fixtures, no internet."""
import hashlib
import json
import re
import socket
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from holosim import envpath_internet_open as op
from holosim.envpath import EnvPathWorkspace, EnvPathError, run_turn, dispatch, make_server, _turn_tools
from holosim.envpath_internet import InternetSearch, AUTHORITY

URL = "https://example.org/source"
BODY = b"<html><head><title>Not body</title></head><body><p>First &amp; second</p><script>ignore()</script><style>hidden</style><div hidden>secret</div><p>Third <b>item</b>.</p><!--comment--></body></html>"


@pytest.mark.parametrize("url", [
    None, "", "http://example.org/", "https://127.0.0.1/", "https://[::1]/",
    "https://2130706433/", "https://0x7f000001/", "https://localhost/",
    "https://foo.local/", "https://foo.home.arpa/", "https://example.org:443/",
    "https://user@example.org/", "https://example.org/?secret=x",
    "https://example.org/#fragment", "https://example.org//other",
    "https://example.org/\nheader", "https://example.org/\\x",
    "https://example.org/%XX",
], ids=["none","empty","http","ipv4","ipv6","decimal","hex","dotless","mdns",
        "home","port","userinfo","query","fragment","double-slash","newline","backslash","bad-percent"])
def test_url_rejected_before_transport(url):
    calls = []
    with pytest.raises(op.InternetOpenError):
        op.InternetOpen(lambda *a: calls.append(a)).open(url)
    assert not calls


@pytest.mark.parametrize("address", ["127.0.0.1", "10.1.2.3", "169.254.169.254",
    "192.168.1.1", "100.64.1.2", "0.0.0.0", "224.1.2.3", "192.0.0.9",
    "198.18.1.2", "240.1.2.3", "203.0.113.1"])
def test_dns_mixed_answer_fails_closed(monkeypatch, address):
    def lookup(*args):
        assert args[:2] == ("example.org.", 443)
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, 443))
                for ip in ("93.184.216.34", address)]
    monkeypatch.setattr(op.socket, "getaddrinfo", lookup)
    with pytest.raises(op.InternetOpenError, match="prohibited"):
        op._public_ipv4("example.org")


def test_projection_receipt_hashes_and_truncation():
    receipt = op.InternetOpen(lambda *a: (BODY, "text/html", "utf-8", "93.184.216.34")).open(URL)
    assert receipt["text"] == "First & second Third item."
    assert receipt["response_sha256"] == hashlib.sha256(BODY).hexdigest()
    assert receipt["projection_sha256"] == hashlib.sha256(receipt["text"].encode()).hexdigest()
    assert receipt["response_bytes"] == len(BODY)
    assert receipt["source_pages_read"] and receipt["premise_status"] == "NOT_VALIDATED"
    assert all(receipt[k] == v for k, v in AUTHORITY.items())
    raw = b"x" * (op.MAX_TEXT + 1)
    r = op.InternetOpen(lambda *a: (raw, "text/plain", None, "93.184.216.34")).open(URL)
    assert r["text"] == "x" * op.MAX_TEXT and r["text_truncated"]
    assert r["projected_chars"] == op.MAX_TEXT + 1


@pytest.mark.parametrize("raw,media,charset", [
    (b"", "text/plain", None), (b"\xff", "text/plain", None),
    (b"<script>ignored</script>", "text/html", None),
    (b" ", "text/plain", "utf-8"), (b"x", "application/pdf", None),
    (b"x", "text/html", "latin-1"),
    pytest.param(b"x" * (op.MAX_BODY + 1), "text/plain", None, id="oversized"),
], ids=None)
def test_projection_rejects_unsupported(raw, media, charset):
    with pytest.raises(op.InternetOpenError):
        op.InternetOpen(lambda *a: (raw, media, charset, "93.184.216.34")).open(URL)


class FakeWire:
    """SocketIO-compatible fixture; records numeric connect and raw request."""
    def __init__(self, reply):
        self.reply = bytearray(reply)
        self.sent = bytearray()
        self.connected = None
        self.closed = False

    def settimeout(self, timeout):
        assert timeout > 0

    def connect(self, address):
        self.connected = address

    def getpeername(self):
        return self.connected

    def sendall(self, content, flags=0):
        self.sent.extend(content)

    def recv_into(self, buffer, size=0, flags=0):
        n = min(len(buffer), len(self.reply))
        buffer[:n] = self.reply[:n]
        del self.reply[:n]
        return n

    def close(self):
        self.closed = True


def wire_fixture(monkeypatch, reply):
    wire = FakeWire(reply)
    seen = []
    def lookup(*args):
        seen.append(("dns", args))
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", 443))]
    class Context:
        def wrap_socket(self, sock, *, server_hostname):
            seen.append(("tls", server_hostname, sock.connected))
            return sock
    monkeypatch.setattr(op.socket, "getaddrinfo", lookup)
    monkeypatch.setattr(op.socket, "socket", lambda *args: wire)
    monkeypatch.setattr(op.ssl, "create_default_context", Context)
    return wire, seen


def test_wire_pinned_ip_tls_hostname_no_cookie_or_proxy(monkeypatch):
    raw = b"Hello"
    wire, seen = wire_fixture(monkeypatch,
        b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: 5\r\n\r\n" + raw)
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    receipt = op.InternetOpen().open(URL)
    assert receipt["text"] == "Hello"
    assert len(seen) == 2 and seen[0][0] == "dns"
    assert seen[1] == ("tls", "example.org", ("93.184.216.34", 443))
    assert wire.sent.startswith(b"GET /source HTTP/1.1\r\n")
    assert b"Host: example.org\r\n" in wire.sent
    assert b"Cookie:" not in wire.sent and b"Authorization:" not in wire.sent
    assert wire.closed


@pytest.mark.parametrize("headers,body", [
    pytest.param(b"HTTP/1.1 302 Found\r\nLocation: https://127.0.0.1/\r\n", b"", id="redirect"),
    pytest.param(b"HTTP/1.1 206 Partial Content\r\nContent-Type: text/plain\r\n", b"x", id="partial"),
    pytest.param(b"HTTP/1.1 200 OK\r\nContent-Type: application/pdf\r\n", b"x", id="pdf"),
    pytest.param(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Encoding: gzip\r\n", b"x", id="gzip"),
    pytest.param(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 1\r\nContent-Length: 1\r\n", b"x", id="duplicate-length"),
    pytest.param(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 1\r\nTransfer-Encoding: chunked\r\n", b"x", id="ambiguous"),
    pytest.param(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 2\r\n", b"x", id="short"),
    pytest.param(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 9999999\r\n", b"", id="oversize"),
    pytest.param(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nTransfer-Encoding: chunked\r\n", b"2\r\nx", id="bad-chunk"),
])
def test_wire_rejects_incomplete_or_unsupported(monkeypatch, headers, body):
    wire, seen = wire_fixture(monkeypatch, headers + b"\r\n" + body)
    with pytest.raises(op.InternetOpenError):
        op.InternetOpen().open(URL)
    assert wire.closed and len(seen) == 2


def test_tls_failure_no_fallback(monkeypatch):
    wire, seen = wire_fixture(monkeypatch, b"")
    class Failure:
        def wrap_socket(self, *a, **kw):
            raise op.ssl.SSLCertVerificationError("bad cert")
    monkeypatch.setattr(op.ssl, "create_default_context", Failure)
    with pytest.raises(op.InternetOpenError):
        op.InternetOpen().open(URL)
    assert wire.closed and not wire.sent


@pytest.fixture
def work(tmp_path):
    from holosim.core import HoloChain
    path = tmp_path/"chain.jsonl"
    HoloChain(path).append("local evidence")
    calls = []
    def search(q):
        return json.dumps({"web": {"results": [{"url": URL, "title": "Source", "description": "Preview"}]}}).encode()
    def fetch(host, path):
        calls.append((host, path))
        return BODY, "text/html", "utf-8", "93.184.216.34"
    return EnvPathWorkspace(path, internet=InternetSearch("brave", search),
                            source_open=op.InternetOpen(fetch)), calls


def chunk(*calls, text=""):
    return {"message": {"content": text, **({"tool_calls": list(calls)} if calls else {})}, "done": True}


def call(name, **arguments):
    return {"function": {"name": name, "arguments": arguments}}


@pytest.mark.parametrize("allow_open,search_first,url,expected", [
    (False, True, URL, False), (True, False, URL, False),
    (True, True, "https://other.org/", False), (True, True, URL, True),
])
def test_model_per_turn_scope_and_budget(work, allow_open, search_first, url, expected):
    workspace, calls = work
    before = workspace.chain_path.read_bytes()
    events = []
    rounds = []
    def model(*args):
        rounds.append(1)
        if len(rounds) == 1 and search_first:
            yield chunk(call("internet_search", query="source"))
        elif len(rounds) == (2 if search_first else 1):
            yield chunk(call("internet_open", url=url), call("internet_open", url=URL))
        else:
            yield chunk(text="Unverified.")
    run_turn(workspace, "search", [], "test", "http://localhost:11434/api/chat",
             threading.Event(), events.append, model, allow_internet=True, allow_open=allow_open)
    opens = [e["result"] for e in events if e.get("name") == "internet_open"]
    assert ("error" not in opens[0]) == expected
    assert "budget" in opens[1]["error"]
    assert calls == ([("example.org", "/source")] if expected else [])
    assert workspace.chain_path.read_bytes() == before
    assert ("internet_open" in [t["function"]["name"] for t in _turn_tools(workspace, True, allow_open)]) == allow_open


def test_closed_schema_and_explicit_permission(work):
    workspace, calls = work
    for args in ({}, {"url": URL, "extra": 1}, {"url": []}):
        with pytest.raises(EnvPathError):
            dispatch(workspace, workspace.snapshot(), "internet_open", args,
                     allow_internet=True, allow_open=True, observed_urls=frozenset({URL}))
    with pytest.raises(EnvPathError):
        run_turn(workspace, "open", [], "test", "http://localhost:11434/api/chat",
                 threading.Event(), lambda e: None, allow_open=True)
    assert not calls


def test_manual_endpoint_and_guards(work, tmp_path):
    workspace, calls = work
    before = workspace.chain_path.read_bytes()
    for selected in (EnvPathWorkspace(workspace.chain_path), workspace):
        server = make_server(selected, port=0, projects_file=tmp_path/"projects.sqlite3")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            page = urlopen(base).read().decode()
            assert ('data-source-open="on"' in page) == (selected is workspace)
            token = re.search(r"token='([^']+)'", page).group(1)
            def post(data, **headers):
                return urlopen(Request(base+"/api/internet-open", data, {
                    "Content-Type": "application/json", "X-EnvPath-Token": token, **headers}), timeout=5)
            data = json.dumps({"url": URL}).encode()
            for raw, headers, status in ((data, {"Origin": "https://foreign.example"}, 403),
                    (data, {"X-EnvPath-Token": "bad"}, 403),
                    (b'{"url":"x","url":"y"}', {}, 400), (b'{"url":"x","extra":true}', {}, 400)):
                with pytest.raises(HTTPError) as exc:
                    post(raw, **headers)
                assert exc.value.code == status
            for flags in ({"allow_open": True}, {"allow_open": 1, "allow_internet": True}):
                payload = {"message":"test", "history":[], "turn_id":"x", **flags}
                with pytest.raises(HTTPError) as exc:
                    urlopen(Request(base+"/api/chat", json.dumps(payload).encode(), {
                        "Content-Type":"application/json", "X-EnvPath-Token":token}), timeout=5)
                assert exc.value.code == 400
            if selected is workspace:
                with post(data) as rr:
                    assert json.load(rr)["text"] == "First & second Third item."
            else:
                with pytest.raises(HTTPError) as exc:
                    post(data)
                assert exc.value.code == 400
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
    assert calls == [("example.org", "/source")]
    assert workspace.chain_path.read_bytes() == before


def test_source_open_in_browser(work, tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    workspace, calls = work
    before = workspace.chain_path.read_bytes()
    original_fetch = workspace.source_open._fetch
    def with_literal_markup(*args):
        raw, media, charset, ip = original_fetch(*args)
        return raw.replace(b"</body>", b"<p>&lt;img src=x&gt;</p></body>"), media, charset, ip
    workspace.source_open = op.InternetOpen(with_literal_markup)
    def model(endpoint, name, messages, cancel):
        if messages[-1]["role"] == "user":
            yield chunk(call("internet_search", query="source"))
        elif messages[-1]["tool_name"] == "internet_search":
            yield chunk(call("internet_open", url=URL))
        else:
            yield chunk(text="Unverified.")
    server = make_server(workspace, port=0, transport=model, projects_file=tmp_path/"projects.sqlite3")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with playwright.sync_playwright() as runtime:
            browser = runtime.chromium.launch(channel="chrome")
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.locator('[data-workspace-pane="evidence"]').evaluate(
                "b=>{if(b.getAttribute('aria-pressed')==='false')b.click()}")
            page.locator("#source-open-panel summary").click()
            page.fill("#source-open-url", URL)
            page.click("#source-open-run")
            page.locator("#source-open-results").get_by_text("Source retrieved · unverified").wait_for()
            assert "First & second Third item." in page.locator("#source-open-results").text_content()
            assert "<img src=x>" in page.locator("#source-open-results").text_content()
            assert page.locator("#source-open-results img, #source-open-results script").count() == 0
            assert page.locator("#source-open-turn").is_disabled()
            page.locator("#internet-turn").check()
            page.locator("#source-open-turn").check()
            page.fill("#message", "Retrieve source")
            page.click("#send")
            page.wait_for_selector("#send:enabled")
            assert calls == [("example.org", "/source")] * 2
            assert not page.locator("#internet-turn").is_checked()
            assert not page.locator("#source-open-turn").is_checked()
            review = page.locator(".answer-review").last
            review.get_by_text("Internet sources · 1").click()
            assert "Projection SHA-256" in review.text_content()
            assert "<img src=x>" in review.text_content()
            assert review.locator("img").count() == 0
            assert not errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    assert workspace.chain_path.read_bytes() == before


def test_same_round_search_cannot_authorize_open(work):
    workspace, actual = work
    events = []
    def model(endpoint, name, messages, cancel):
        if messages[-1]["role"] == "user":
            yield chunk(call("internet_search", query="source"), call("internet_open", url=URL))
        else:
            yield chunk(text="Unverified.")
    run_turn(workspace, "search", [], "test", "http://localhost:11434/api/chat",
             threading.Event(), events.append, model, allow_internet=True, allow_open=True)
    assert not actual
    assert "exactly match" in next(e["result"]["error"] for e in events if e.get("name") == "internet_open")


def test_concurrent_open_rejected():
    started, release = threading.Event(), threading.Event()
    receipts = []
    def fetch(*args):
        started.set()
        assert release.wait(5)
        return b"source", "text/plain", None, "93.184.216.34"
    observer = op.InternetOpen(fetch)
    thread = threading.Thread(target=lambda: receipts.append(observer.open(URL)))
    thread.start()
    try:
        assert started.wait(5)
        with pytest.raises(op.InternetOpenError, match="progress"):
            observer.open(URL)
    finally:
        release.set()
        thread.join(5)
    assert len(receipts) == 1


def test_model_json_compatibility_and_new_turn_no_inheritance(work):
    workspace, actual = work
    events = []
    def model(endpoint, name, messages, cancel):
        if messages[-1]["role"] == "user":
            yield chunk(text=json.dumps({"name": "internet_search", "arguments": {"query": "one"}}))
        elif messages[-1]["tool_name"] == "internet_search":
            yield chunk(text=json.dumps({"name": "internet_open", "arguments": {"url": URL}}))
        else:
            yield chunk(text="Unverified.")
    run_turn(workspace, "search", [], "test", "http://localhost:11434/api/chat",
             threading.Event(), events.append, model, allow_internet=True, allow_open=True)
    assert actual == [("example.org", "/source")]
    def second(endpoint, name, messages, cancel):
        if messages[-1]["role"] == "user":
            yield chunk(call("internet_open", url=URL))
        else:
            yield chunk(text="Unverified.")
    run_turn(workspace, "open again", [{"role":"assistant", "content":URL}],
             "test", "http://localhost:11434/api/chat", threading.Event(), events.append,
             second, allow_internet=True, allow_open=True)
    assert actual == [("example.org", "/source")]
    assert "exactly match" in [e["result"] for e in events if e.get("name")=="internet_open"][-1]["error"]


def test_deadline_after_dns_prevents_connect(monkeypatch):
    monkeypatch.setattr(op, "_public_ipv4", lambda host: "93.184.216.34")
    ticks = iter([0.0, 11.0])
    monkeypatch.setattr(op.time, "monotonic", lambda: next(ticks))
    wire = FakeWire(b"")
    monkeypatch.setattr(op.socket, "socket", lambda *a: wire)
    with pytest.raises(op.InternetOpenError, match="deadline"):
        op._fetch("example.org", "/source")
    assert wire.connected is None and wire.closed


def test_chain_change_rejects_model_open(work):
    workspace, actual = work
    from holosim.core import HoloChain
    snapshot = workspace.snapshot()
    HoloChain(workspace.chain_path).append("new local evidence")
    with pytest.raises(EnvPathError):
        dispatch(workspace, snapshot, "internet_open", {"url": URL},
                 allow_internet=True, allow_open=True, observed_urls=frozenset({URL}))
    assert not actual


def test_wire_timeout_rejected(monkeypatch):
    wire, _ = wire_fixture(monkeypatch, b"")
    def timeout(*args):
        raise socket.timeout("unavailable")
    wire.recv_into = timeout
    with pytest.raises(op.InternetOpenError, match="timed out"):
        op.InternetOpen().open(URL)
    assert wire.closed


def test_wire_success_with_chunked_and_reject_partial_range(monkeypatch):
    prefix = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n"
    wire, _ = wire_fixture(monkeypatch, prefix + b"Transfer-Encoding: chunked\r\n\r\n5\r\nHello\r\n0\r\n\r\n")
    assert op.InternetOpen().open(URL)["text"] == "Hello" and wire.closed
    # A nominal 200 must not imply a complete body when Content-Range is declared.
    wire, _ = wire_fixture(monkeypatch, prefix + b"Content-Range: bytes 0-0/2\r\nContent-Length: 1\r\n\r\nx")
    with pytest.raises(op.InternetOpenError):
        op.InternetOpen().open(URL)
    assert wire.closed
