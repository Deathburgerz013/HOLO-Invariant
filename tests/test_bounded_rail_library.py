"""Bounded rail compartment indexing and retrieval."""
import hashlib
import pytest


def test_rail_library_preserves_exact_compartments():
    from holosim.library import build_library
    from holosim.library_rail import build_rail_library, check_rail_library, retrieve_rail_library
    from holosim.spine_protocol import extract_compartment_frames
    text = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\r\n|================|\r\n| }==============|\r\n| | FRAME_ID: alpha\r\n| | quantum measurement\r\n| }==============|\r\n| | FRAME_ID: beta\r\ndetached quantum claim\r\n| | quantum evidence\r\n| }==============|\r\n"
    raw = text.encode("utf-8")
    sources = {"docs/B.md":raw,"docs/A.md":raw}
    index = build_rail_library(sources)
    assert index == build_rail_library(dict(reversed(list(sources.items()))))
    assert index["library_index_sha256"] == build_library(sources)["index_sha256"]
    assert index["frame_count"] == 4
    assert check_rail_library(sources,index) is True
    expected = extract_compartment_frames(text)
    assert len(expected) == 2
    for doc in index["documents"]:
        assert doc["source_sha256"] == hashlib.sha256(raw).hexdigest()
        assert len(doc["frames"]) == 2
        assert doc["unframed_lines_after_rail_start"] == [8]
        for frame,original in zip(doc["frames"],expected):
            assert frame["frame_id"] == original["frame_id"]
            assert frame["source_start_line"] == original["source_start_line"]
            assert frame["source_end_line"] == original["source_end_line"]
            span = frame["span"]
            content = text[span["start_offset"]:span["end_offset"]]
            assert content.splitlines() == original["source_lines"]
            assert frame["raw_sha256"] == hashlib.sha256(content.encode("utf-8")).hexdigest()
        assert doc["frames"][0]["frame_status"] == "RAIL_ONLY"
        assert doc["frames"][1]["frame_status"] == "CONTAINS_DETACHED_TEXT"
        assert doc["frames"][1]["detached_lines"] == [8]
    result = retrieve_rail_library(sources,index,"quantum",limit=3)
    assert result["rail_index_sha256"] == index["index_sha256"]
    assert result["total_matches"] == 4
    assert len(result["matches"]) == 3
    assert result["truncated"] is True
    assert [row["path"] for row in result["matches"]] == ["docs/A.md","docs/A.md","docs/B.md"]
    for match in result["matches"]:
        span = match["match_span"]
        assert text[span["start_offset"]:span["end_offset"]].lower() == "quantum"
    for receipt in (index,result):
        assert receipt["accepted"] is receipt["truth_claimed"] is False
        assert receipt["write_authority"] == receipt["execution_authority"] == "NONE"


def test_rail_library_distinguishes_source_encoding():
    from holosim.library_rail import build_rail_library, check_rail_library, retrieve_rail_library
    text = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\n| }=======|\n| | \u03b1 quantum [x]\n| }=======|\n"
    lf = {"A.md":text.encode("utf-8")}
    crlf = {"A.md":text.replace("\n","\r\n").encode("utf-8")}
    first,second = build_rail_library(lf),build_rail_library(crlf)
    a,b = [index["documents"][0]["frames"][0] for index in (first,second)]
    assert a["frame_id"] == b["frame_id"]
    assert a["raw_sha256"] != b["raw_sha256"]
    assert first["index_sha256"] != second["index_sha256"]
    assert check_rail_library(crlf,first) is False
    for sources,index in ((lf,first),(crlf,second)):
        result = retrieve_rail_library(sources,index,"QUANTUM")
        match = result["matches"][0]
        span = match["frame"]["span"]
        assert hashlib.sha256(sources["A.md"][span["start_byte"]:span["end_byte"]]).hexdigest() == match["frame"]["raw_sha256"]
        span = match["match_span"]
        assert sources["A.md"][span["start_byte"]:span["end_byte"]] == b"quantum"
        assert span["start_byte"] > span["start_offset"]
        excerpt = match["excerpt_span"]
        assert sources["A.md"].decode("utf-8")[excerpt["start_offset"]:excerpt["end_offset"]] == match["excerpt"]
        assert retrieve_rail_library(sources,index,"[x]")["total_matches"] == 1
        assert retrieve_rail_library(sources,index,".*")["total_matches"] == 0


def test_rail_library_rejects_rehashed_alterations():
    from copy import deepcopy
    from holosim.canonical import stable_hash
    from holosim.library import LibraryError
    from holosim.library_rail import build_rail_library, check_rail_library, retrieve_rail_library
    sources = {"A.md":"\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\n| | quantum\n".encode("utf-8")}
    index = build_rail_library(sources)
    for field,value in (("version",True),("accepted",True),("frame_count",0),("rail_grammar_status","VERIFIED")):
        altered = deepcopy(index)
        altered[field] = value
        altered.pop("index_sha256")
        altered["index_sha256"] = stable_hash(altered)
        assert check_rail_library(sources,altered) is False
        with pytest.raises(LibraryError):
            retrieve_rail_library(sources,altered,"quantum")
    altered = deepcopy(index)
    altered["documents"][0]["frames"][0]["span"]["start_byte"] += 1
    altered.pop("index_sha256")
    altered["index_sha256"] = stable_hash(altered)
    assert check_rail_library(sources,altered) is False


def test_rail_library_boundaries(monkeypatch):
    from holosim.library import LibraryError
    from holosim import library_rail as rail
    raw = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\n| }=======|\n| | quantum\n| }=======|\n| | quantum\n".encode("utf-8")
    sources = {"A.md":raw}
    index = rail.build_rail_library(sources)
    for query in (""," ","x"*201,"\x00","\ud800",None,True):
        with pytest.raises(LibraryError):
            rail.retrieve_rail_library(sources,index,query)
    for limit in (0,13,True,1.5,None):
        with pytest.raises(LibraryError):
            rail.retrieve_rail_library(sources,index,"quantum",limit=limit)
    empty = {"A.md":"\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\nquantum\n".encode("utf-8")}
    empty_index = rail.build_rail_library(empty)
    assert empty_index["frame_count"] == 0
    assert rail.retrieve_rail_library(empty,empty_index,"quantum")["matches"] == []
    monkeypatch.setattr(rail,"MAX_SOURCE_LINES",4)
    with pytest.raises(LibraryError):
        rail.build_rail_library(sources)
    monkeypatch.setattr(rail,"MAX_SOURCE_LINES",16384)
    monkeypatch.setattr(rail,"MAX_TOTAL_LINES",9)
    with pytest.raises(LibraryError):
        rail.build_rail_library({"A.md":raw,"B.md":raw})
    monkeypatch.setattr(rail,"MAX_TOTAL_LINES",65536)
    monkeypatch.setattr(rail,"MAX_SOURCE_FRAMES",1)
    with pytest.raises(LibraryError):
        rail.build_rail_library(sources)
    monkeypatch.setattr(rail,"MAX_SOURCE_FRAMES",1024)
    monkeypatch.setattr(rail,"MAX_TOTAL_FRAMES",3)
    with pytest.raises(LibraryError):
        rail.build_rail_library({"A.md":raw,"B.md":raw})


def test_committed_rail_library_reconstruction(tmp_path):
    import subprocess
    from holosim.canonical import stable_hash
    from holosim.library import LibraryError
    from holosim.library_git import build_committed_library
    from holosim.library_rail import build_rail_library, build_committed_rail_library, check_committed_rail_library, retrieve_committed_rail_library
    repo = tmp_path/"repo"
    repo.mkdir()
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL).decode().strip()
    git("init")
    git("config","user.name","Test")
    git("config","user.email","test@example.invalid")
    git("config","core.autocrlf","false")
    raw = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\r\n| }=======|\r\n| | quantum\r\n| }=======|\r\n".encode("utf-8")
    (repo/"A.md").write_bytes(raw)
    git("add","A.md")
    git("commit","-m","Recorded rail")
    commit = git("rev-parse","HEAD")
    paths = ["A.md"]
    parent = build_committed_library(repo,commit,paths)
    receipt = build_committed_rail_library(repo,commit,paths)
    assert receipt["commit"] == commit
    assert receipt["library_sha256"] == parent["receipt_sha256"]
    assert receipt["objects"] == parent["objects"]
    assert receipt["rail_index"] == build_rail_library({"A.md":raw})
    (repo/"A.md").write_bytes(raw+b"Changed working copy")
    before = git("status","--porcelain")
    assert check_committed_rail_library(repo,commit,paths,receipt) is True
    result = retrieve_committed_rail_library(repo,commit,paths,receipt,"quantum")
    assert result["rail_library_sha256"] == receipt["receipt_sha256"]
    assert result["retrieval"]["total_matches"] == 1
    assert result["retrieval"]["matches"][0]["source_sha256"] == hashlib.sha256(raw).hexdigest()
    assert build_committed_library(repo,commit,paths) == parent
    altered = {**receipt,"write_authority":"GRANTED"}
    altered.pop("receipt_sha256")
    altered["receipt_sha256"] = stable_hash(altered)
    assert check_committed_rail_library(repo,commit,paths,altered) is False
    with pytest.raises(LibraryError):
        retrieve_committed_rail_library(repo,commit,paths,altered,"quantum")
    for invalid in ("HEAD",commit[:7],"0"*40):
        with pytest.raises(LibraryError):
            build_committed_rail_library(repo,invalid,paths)
    assert git("status","--porcelain") == before
    assert (repo/"A.md").read_bytes() == raw+b"Changed working copy"
    for value in (receipt,result):
        assert value["accepted"] is value["truth_claimed"] is False
        assert value["write_authority"] == value["execution_authority"] == "NONE"


def test_rail_library_preserves_unframed_text_outside_compartments():
    from holosim.library_rail import build_rail_library,retrieve_rail_library
    raw = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\n| }=======|\n| | quantum\n| }=======|\ndetached outside claim\n".encode("utf-8")
    sources = {"A.md":raw}
    index = build_rail_library(sources)
    document = index["documents"][0]
    assert document["rail_continuous"] is False
    assert document["unframed_lines_after_rail_start"] == [5]
    assert len(document["frames"]) == 1
    assert document["frames"][0]["frame_status"] == "RAIL_ONLY"
    assert document["frames"][0]["detached_lines"] == []
    assert retrieve_rail_library(sources,index,"outside")["total_matches"] == 0
    assert retrieve_rail_library(sources,index,"quantum")["total_matches"] == 1
    assert index["rail_grammar_status"] == "NOT_EVALUATED"
