"""Bounded Spine indexing, retrieval and source reconstruction."""
import hashlib
import pytest


def test_library_preserves_source_identity_and_retrieval():
    from holosim.library import LibraryError, build_library, check_library, retrieve_library
    text = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\r\n# Observation\r\nquantum measurement\r\n"
    raw = text.encode("utf-8")
    sources = {"docs/B_Spine.md":raw,"docs/A_Spine.md":raw}
    index = build_library(sources)
    assert index == build_library(dict(reversed(list(sources.items()))))
    assert [row["path"] for row in index["documents"]] == sorted(sources)
    for row in index["documents"]:
        assert row["source_sha256"] == hashlib.sha256(raw).hexdigest()
        assert row["bytes"] == len(raw)
        section = row["sections"][0]
        span = section["span"]
        section_text = text[span["start_offset"]:span["end_offset"]]
        assert section["sha256"] == hashlib.sha256(section_text.encode()).hexdigest()
    assert check_library(sources,index) is True
    result = retrieve_library(sources,index,"quantum",limit=5)
    assert result["index_sha256"] == index["index_sha256"]
    observation = result["observation"]
    assert observation["version"] == 3
    assert observation["total_matches"] == 2
    assert {row["path"] for row in observation["results"]} == set(sources)
    assert all(row["content_hash"] == hashlib.sha256(raw).hexdigest() for row in observation["results"])
    for receipt in (index,result):
        assert receipt["accepted"] is receipt["truth_claimed"] is False
        assert receipt["write_authority"] == receipt["execution_authority"] == "NONE"
    changed = {**sources,"docs/A_Spine.md":raw+b"changed"}
    assert check_library(changed,index) is False
    assert check_library(sources,{**index,"write_authority":"GRANTED"}) is False
    with pytest.raises(LibraryError):
        retrieve_library(changed,index,"quantum")


def test_library_rejects_invalid_sources():
    from holosim.library import LibraryError, build_library, check_library, MAX_DOCUMENTS, MAX_SOURCE_BYTES, MAX_TOTAL_BYTES, MAX_SECTIONS
    raw = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\n# Observation\n".encode("utf-8")
    index = build_library({"docs/A.md":raw})
    for path in ("", "/absolute.md", "../A.md", "docs/../A.md", "docs//A.md", "docs\\A.md", "C:/A.md", "docs/\x00A.md", True):
        with pytest.raises(LibraryError):
            build_library({path:raw})
    for invalid in ("text", bytearray(raw), b"", b"\xff", b"No recognition header", raw+b"\x00", raw+b" " * MAX_SOURCE_BYTES, raw+b"# Section\n" * (MAX_SECTIONS+1)):
        with pytest.raises(LibraryError):
            build_library({"docs/A.md":invalid})
        assert check_library({"docs/A.md":invalid},index) is False
    with pytest.raises(LibraryError):
        build_library({f"docs/{i}.md":raw for i in range(MAX_DOCUMENTS+1)})
    large = raw+b" " * (MAX_SOURCE_BYTES-len(raw))
    with pytest.raises(LibraryError):
        build_library({f"docs/{i}.md":large for i in range(MAX_TOTAL_BYTES//MAX_SOURCE_BYTES+1)})


def test_library_rejects_rehashed_index_alterations():
    from copy import deepcopy
    from holosim.canonical import stable_hash
    from holosim.library import LibraryError, build_library, check_library, retrieve_library
    sources = {"docs/A.md":"\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\n# Observation\nquantum\n".encode("utf-8")}
    index = build_library(sources)
    for field,value in (("version",True),("accepted",True),("document_count",2),("extra",None)):
        altered = deepcopy(index)
        altered[field] = value
        altered.pop("index_sha256")
        altered["index_sha256"] = stable_hash(altered)
        assert check_library(sources,altered) is False
        with pytest.raises(LibraryError):
            retrieve_library(sources,altered,"quantum")
    altered = deepcopy(index)
    altered["documents"][0]["sections"][0]["span"]["start_offset"] += 1
    altered.pop("index_sha256")
    altered["index_sha256"] = stable_hash(altered)
    assert check_library(sources,altered) is False


def test_library_retrieval_bounds():
    from holosim.library import LibraryError, build_library, retrieve_library
    raw = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\n# Observation\nquantum measurement\n".encode("utf-8")
    sources = {"docs/A.md":raw,"docs/B.md":raw}
    index = build_library(sources)
    for query in ("", " ", "x"*201, "\x00", "\ud800", None, True):
        with pytest.raises(LibraryError):
            retrieve_library(sources,index,query)
    for limit in (0,13,-1,True,1.5,None):
        with pytest.raises(LibraryError):
            retrieve_library(sources,index,"quantum",limit=limit)
    result = retrieve_library(sources,index,"quantum",limit=1)
    assert result["observation"]["total_matches"] == 2
    assert len(result["observation"]["results"]) == 1
    assert retrieve_library(sources,index,"quantum",limit=1) == result
    absent = retrieve_library(sources,index,"zzzzunmatched")
    assert absent["observation"]["total_matches"] == 0
    assert absent["observation"]["results"] == []


def test_committed_library_preserves_recorded_sources(tmp_path):
    import subprocess
    from holosim.library import LibraryError
    from holosim.library_git import build_committed_library, check_committed_library, retrieve_committed_library
    repo = tmp_path/"repo"
    repo.mkdir()
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL).decode().strip()
    git("init")
    git("config","user.name","Test")
    git("config","user.email","test@example.invalid")
    git("config","core.autocrlf","false")
    raw = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\r\n# Observation\r\nquantum measurement\r\n".encode("utf-8")
    (repo/"A.md").write_bytes(raw)
    (repo/"B.md").write_bytes(raw)
    git("add","A.md","B.md")
    git("commit","-m","Recorded Spines")
    commit = git("rev-parse","HEAD")
    paths = ["B.md","A.md"]
    receipt = build_committed_library(repo,commit,paths)
    assert receipt == build_committed_library(repo,commit,list(reversed(paths)))
    assert receipt["commit"] == commit
    assert receipt["index"]["document_count"] == 2
    assert all(row["source_sha256"] == hashlib.sha256(raw).hexdigest() for row in receipt["index"]["documents"])
    assert receipt["accepted"] is receipt["truth_claimed"] is False
    assert receipt["write_authority"] == receipt["execution_authority"] == "NONE"
    (repo/"A.md").write_bytes(raw+b"Modified working copy")
    (repo/"C.md").write_bytes(raw)
    before = git("status","--porcelain")
    assert check_committed_library(repo,commit,paths,receipt) is True
    result = retrieve_committed_library(repo,commit,paths,receipt,"quantum")
    assert result["library_sha256"] == receipt["receipt_sha256"]
    assert result["retrieval"]["observation"]["total_matches"] == 2
    assert git("status","--porcelain") == before
    assert (repo/"A.md").read_bytes() == raw+b"Modified working copy"
    assert check_committed_library(repo,commit,paths,{**receipt,"accepted":True}) is False
    for invalid in ("HEAD",commit[:7],"0"*40):
        with pytest.raises(LibraryError):
            build_committed_library(repo,invalid,paths)
    for invalid in (["C.md"],["../A.md"],["A.md","A.md"],["*.md"],[":(glob)*.md"],[]):
        with pytest.raises(LibraryError):
            build_committed_library(repo,commit,invalid)
    git("add","A.md")
    git("commit","-m","Changed Spine")
    newer = git("rev-parse","HEAD")
    assert check_committed_library(repo,newer,paths,receipt) is False
    assert check_committed_library(repo,commit,paths,receipt) is True


def test_committed_library_rejects_object_boundaries(tmp_path,monkeypatch):
    import subprocess
    from holosim.canonical import stable_hash
    from holosim.library import LibraryError, MAX_SOURCE_BYTES
    from holosim.library_git import build_committed_library, check_committed_library, retrieve_committed_library
    repo = tmp_path/"repo"
    repo.mkdir()
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL).decode().strip()
    git("init")
    git("config","user.name","Test")
    git("config","user.email","test@example.invalid")
    git("config","core.autocrlf","false")
    raw = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\n# Observation\nquantum\n".encode("utf-8")
    (repo/"A.md").write_bytes(raw)
    (repo/"oversized.md").write_bytes(raw+b" "*MAX_SOURCE_BYTES)
    (repo/"plain.md").write_bytes(b"No recognition header")
    (repo/"nested").mkdir()
    (repo/"nested"/"B.md").write_bytes(raw)
    git("add","A.md","oversized.md","plain.md","nested/B.md")
    blob = git("hash-object","A.md")
    git("update-index","--add","--cacheinfo",f"120000,{blob},link.md")
    git("commit","-m","Object boundary control")
    commit = git("rev-parse","HEAD")
    git("-c","tag.gpgSign=false","tag","-a","control","-m","Annotated tag")
    tag = git("rev-parse","control")
    tree = git("rev-parse","HEAD^{tree}")
    before = git("status","--porcelain")
    for identity in (blob,tree,tag):
        with pytest.raises(LibraryError):
            build_committed_library(repo,identity,["A.md"])
    for path in ("link.md","nested","oversized.md","plain.md","absent.md"):
        with pytest.raises(LibraryError):
            build_committed_library(repo,commit,["A.md",path])
    receipt = build_committed_library(repo,commit,["A.md","nested/B.md"])
    assert receipt["index"]["document_count"] == 2
    altered = {**receipt,"execution_authority":"GRANTED"}
    altered.pop("receipt_sha256")
    altered["receipt_sha256"] = stable_hash(altered)
    assert check_committed_library(repo,commit,["A.md","nested/B.md"],altered) is False
    with pytest.raises(LibraryError):
        retrieve_committed_library(repo,commit,["A.md","nested/B.md"],altered,"quantum")
    assert check_committed_library(repo,commit,["A.md"],receipt) is False
    monkeypatch.setenv("GIT_DIR",str(tmp_path/"nonexistent"))
    assert check_committed_library(repo,commit,["A.md","nested/B.md"],receipt) is True
    monkeypatch.delenv("GIT_DIR")
    assert git("status","--porcelain") == before
