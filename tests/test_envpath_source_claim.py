"""Source/reply binding, literal checks and operator-only interpretation."""
import hashlib
import json
import re
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from holosim.envpath import EnvPathWorkspace, make_server
from holosim.envpath_internet import InternetSearch
from holosim.envpath_internet_open import InternetOpen
from holosim.envpath_source_claim import examine_source_claim, source_binding

URL = "https://example.org/source"
ANSWER = "😀 Claude wrote the post. Claude wrote the post."
SOURCE = "😀 Canyon wrote the post. <img src=x> aaa"
KEY = b"test only"


@pytest.fixture
def payload():
    source = InternetOpen(lambda *_: (SOURCE.encode(), "text/plain", "utf-8", "93.184.216.34")).open(URL)
    return {"answer": ANSWER, "source": source, "binding": source_binding(KEY, ANSWER, source),
            "claim": "Claude wrote the post.", "source_quote": "Canyon wrote the post.",
            "relation": "CONTRADICTS", "note": "Different names; operator interpretation."}


def check(data, key=KEY):
    return examine_source_claim(json.dumps(data).encode(), key)


def test_exact_membership_and_denied_authority(payload):
    r = check(payload)
    assert r["claim"] == {"quote": payload["claim"], "status": "FOUND", "occurrences": 2,
                          "first_start": 2, "first_end": 24}
    assert r["source_quote"]["first_start"] == 2
    assert r["source_quote"]["occurrences"] == 1
    assert r["reply_sha256"] == hashlib.sha256(ANSWER.encode()).hexdigest()
    assert r["projection_sha256"] == payload["source"]["projection_sha256"]
    assert r["response_sha256"] == payload["source"]["response_sha256"]
    assert r["operator_interpretation"] == "CONTRADICTS"
    assert r["semantic_status"] == "NOT_EVALUATED" and not r["source_body_replayed"]
    assert r["accepted"] is r["truth_claimed"] is False
    assert r["write_authority"] == r["execution_authority"] == "NONE"


@pytest.mark.parametrize("quote,count", [("aa", 2), ("AAA", 0), ("Canyon  wrote", 0), ("<img src=x>", 1)])
def test_literal_overlap_and_absence(payload, quote, count):
    payload.update(source_quote=quote, relation="UNRESOLVED", note="")
    r = check(payload)["source_quote"]
    assert r["occurrences"] == count
    assert r["status"] == ("FOUND" if count else "NOT_FOUND")
    if not count:
        assert r["first_start"] is r["first_end"] is None


@pytest.mark.parametrize("field,value", [
    ("claim", "Claude wrote the Post."), ("source_quote", "not present"),
    ("relation", "VERIFIED"), ("relation", []), ("note", ""),
    ("claim", " "), ("source_quote", "x"*1201), ("note", "\ud800"),
    ("binding", "é"*64), ("binding", "0"*64), ("answer", "changed"),
])
def test_invalid_selection_or_binding(payload, field, value):
    payload[field] = value
    with pytest.raises(ValueError):
        check(payload)


@pytest.mark.parametrize("field,value", [
    ("url", "https://elsewhere.org/"), ("response_sha256", "f"*64),
    ("retrieved_at", "different"), ("text", "altered"), ("accepted", True),
])
def test_changed_receipt_rejected(payload, field, value):
    payload["source"][field] = value
    with pytest.raises(ValueError):
        check(payload)


def test_recomputed_hash_is_not_a_session_binding(payload):
    with pytest.raises(ValueError):
        check(payload, b"another session")
    source = payload["source"]
    source["text"] = "fabricated"
    source["projection_sha256"] = hashlib.sha256(b"fabricated").hexdigest()
    with pytest.raises(ValueError):
        check(payload)
    source["projection_sha256"] = "0"*64
    payload["binding"] = source_binding(KEY, ANSWER, source)
    with pytest.raises(ValueError, match="projection hash"):
        check(payload)


def test_closed_request_and_size(payload):
    for raw in (b'{"answer":"a","answer":"b"}', b"[]", b" "*65537,
                b"\xff", json.dumps({**payload, "accepted": True}).encode()):
        with pytest.raises(ValueError):
            examine_source_claim(raw, KEY)


def model(endpoint, name, messages, cancel):
    def call(tool, **args):
        return {"message": {"tool_calls": [{"function": {"name": tool, "arguments": args}}]}, "done": True}
    if messages[-1]["role"] == "user":
        if messages[-1]["content"] == "no search":
            yield {"message": {"content": ANSWER}, "done": True}
        else:
            yield call("internet_search", query="source")
    elif messages[-1]["tool_name"] == "internet_search":
        url = "https://other.org/" if any(m.get("content") == "failed open" for m in messages if m["role"] == "user") else URL
        yield call("internet_open", url=url)
    elif any(m.get("content") == "incomplete" for m in messages if m["role"] == "user"):
        yield {"message": {"content": "partial"}, "done": False}
    else:
        yield {"message": {"content": ANSWER}, "done": True}


@pytest.fixture
def workspace(tmp_path):
    path = tmp_path / "chain.jsonl"
    return EnvPathWorkspace(path, internet=InternetSearch("brave", lambda q: json.dumps(
        {"web": {"results": [{"url": URL, "title": "source", "description": "preview"}]}}).encode()),
        source_open=InternetOpen(lambda *_: (SOURCE.encode(), "text/plain", "utf-8", "93.184.216.34")))


@pytest.fixture
def server(workspace, tmp_path):
    srv = make_server(workspace, port=0, transport=model, projects_file=tmp_path/"projects.sqlite3")
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{srv.server_port}"
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join()


def test_completed_turn_binding_and_guards(server, workspace, payload):
    token = re.search(r"token='([^']+)'", urlopen(server).read().decode()).group(1)

    def post(route, data, **headers):
        return urlopen(Request(server+"/api/"+route, json.dumps(data).encode(),
                               {"Content-Type":"application/json", "X-EnvPath-Token":token, **headers}), timeout=5)

    def turn(message):
        return [json.loads(line) for line in post("chat", {"message": message, "history": [],
            "turn_id":"one", "allow_open":True, "allow_internet":True})]

    events = turn("search")
    done = events[-1]
    source = next(e["result"] for e in events if e.get("name") == "internet_open")
    real = {**payload, "answer":done["answer"], "source":source, "binding":done["source_claim_binding"]}
    assert json.load(post("source-claim-examination", real))["binding_status"] == "MATCHED_SERVER_SESSION"
    assert not any("source_claim_binding" in e for e in turn("no search"))
    assert not any("source_claim_binding" in e for e in turn("incomplete"))
    failed = turn("failed open")
    assert any(e.get("name") == "internet_open" and "error" in e["result"] for e in failed)
    assert not any("source_claim_binding" in e for e in failed)
    second = turn("search")
    later = next(e["result"] for e in second if e.get("name") == "internet_open")
    manual = json.load(post("internet-open", {"url":URL}))
    for invalid in ({**real, "source":manual}, {**real, "source":later},
                    {**real,"answer":"another reply"}, {**real,"binding":"0"*64}):
        with pytest.raises(HTTPError) as e:
            post("source-claim-examination", invalid)
        assert e.value.code == 400
    for headers in ({"Origin":"https://foreign.example"}, {"X-EnvPath-Token":"bad"}):
        with pytest.raises(HTTPError) as e:
            post("source-claim-examination", real, **headers)
        assert e.value.code == 403
    assert not workspace.chain_path.exists()


def test_source_claim_in_browser(server, workspace):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="chrome")
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(server)
        page.locator("#internet-turn").check()
        page.locator("#source-open-turn").check()
        page.fill("#message", "search")
        page.click("#send")
        page.wait_for_selector("#send:enabled")
        page.get_by_text("Internet sources · 1").click()
        panel = page.locator(".source-claim-panel")
        panel.locator("summary").click()
        panel.get_by_label("Exact claim from reply").fill("Claude wrote the post.")
        panel.get_by_label("Source wording to check").fill("Canyon wrote the post.")
        panel.get_by_label("Operator interpretation").select_option("CONTRADICTS")
        panel.get_by_label("Interpretation note").fill("Names differ.")
        panel.get_by_role("button", name="Examine excerpts").click()
        panel.get_by_text("Examination 1 · CONTRADICTS (operator interpretation)").wait_for()
        panel.get_by_label("Source wording to check").fill("<img src=x>")
        panel.get_by_label("Operator interpretation").select_option("UNRESOLVED")
        panel.get_by_role("button", name="Examine excerpts").click()
        panel.get_by_text("Examination 2 · UNRESOLVED (operator interpretation)").wait_for()
        assert panel.locator(".review-note").count() == 2
        assert panel.locator("img").count() == 0
        with page.expect_download() as download:
            panel.get_by_role("button", name="Download examination JSON").first.click()
        report = json.loads(download.value.path().read_text(encoding="utf-8"))
        assert report["result"]["operator_interpretation"] == "UNRESOLVED"
        assert report["source"]["text"] == SOURCE
        assert "binding" not in report
        assert not errors
        page.click("#new-chat")
        assert page.locator(".source-claim-panel").count() == 0
        browser.close()
    assert not workspace.chain_path.exists()
