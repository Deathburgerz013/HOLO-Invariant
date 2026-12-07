import pytest

from holosim.core import HoloChain
from holosim.information_dispensary import lookup_claim


def test_lookup_preserves_recorded_status_and_lineage(tmp_path):
    chain = HoloChain(tmp_path / "chain.jsonl")
    original = chain.append("original")
    idx = original["idx"]
    unchecked = lookup_claim(chain, idx)
    assert unchecked["claim"]["status"] == "UNCHECKED"

    first = chain.revalidate(idx, "HELD", "fixture evidence", "fixture check")
    held = lookup_claim(chain, idx)
    assert held["decision"] == "FOUND"
    assert held["source"] == {"root_hash": first["hash"], "total_entries": 2}
    assert held["claim"]["status"] == "HELD"
    assert held["claim"]["content"] == "original"
    assert held["claim"]["revalidated_by"] == first["idx"]

    correction = chain.correct(idx, "corrected", "fixture correction")
    stale = lookup_claim(chain, idx)
    assert stale["source"] == {"root_hash": correction["hash"], "total_entries": 3}
    assert stale["claim"]["status"] == "STALE"
    assert stale["claim"]["content"] == "corrected"
    assert stale["claim"]["original_hash"] == original["hash"]
    assert stale["claim"]["corrected_by"] == correction["idx"]
    assert stale["claim"]["correction_history"] == [correction["idx"]]
    assert stale["claim"]["revalidation_history"] == [first["idx"]]
    assert "revalidated_by" not in stale["claim"]

    second = chain.revalidate(idx, "HELD", "fresh fixture evidence", "fixture check")
    verified = lookup_claim(chain, idx)
    assert verified["source"] == {"root_hash": second["hash"], "total_entries": 4}
    assert verified["claim"]["status"] == "HELD"
    assert verified["claim"]["revalidated_by"] == second["idx"]
    assert verified["claim"]["revalidation_history"] == [first["idx"], second["idx"]]
    assert verified["truth_claimed"] is False
    assert verified["accepted"] is False
    assert verified["write_authority"] == verified["execution_authority"] == "NONE"


def test_missing_claim_and_empty_chain_return_no_claim(tmp_path):
    path = tmp_path / "chain.jsonl"
    chain = HoloChain(path)
    assert lookup_claim(chain, 1) == {
        "decision": "NOT_FOUND",
        "target_idx": 1,
        "source": {"root_hash": None, "total_entries": 0},
        "claim": None,
        "truth_claimed": False,
        "accepted": False,
        "write_authority": "NONE",
        "execution_authority": "NONE",
    }
    assert list(tmp_path.iterdir()) == []

    original = chain.append("original")
    correction = chain.correct(original["idx"], "corrected", "fixture correction")
    for idx in (correction["idx"], correction["idx"] + 1):
        result = lookup_claim(chain, idx)
        assert result["decision"] == "NOT_FOUND"
        assert result["claim"] is None
        assert result["source"] == {"root_hash": correction["hash"], "total_entries": 2}


def test_lookup_uses_one_read_without_writing(tmp_path, monkeypatch):
    path = tmp_path / "chain.jsonl"
    chain = HoloChain(path)
    original = chain.append("original")
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    load_and_verify = chain.load_and_verify
    reads = []

    def load_once():
        reads.append(True)
        assert len(reads) == 1
        return load_and_verify()

    monkeypatch.setattr(chain, "load_and_verify", load_once)
    result = lookup_claim(chain, original["idx"])
    assert reads == [True]
    assert result["source"]["root_hash"] == original["hash"]
    assert result["claim"]["content"] == original["content"]
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_lookup_rejects_tampered_chain(tmp_path):
    path = tmp_path / "chain.jsonl"
    chain = HoloChain(path)
    original = chain.append("original")
    path.write_bytes(path.read_bytes().replace(b'"original"', b'"tampered"'))

    with pytest.raises(ValueError, match="Hash mismatch"):
        lookup_claim(chain, original["idx"])


@pytest.mark.parametrize("target_idx", [True, 0, -1, "1"])
def test_lookup_requires_positive_integer_index(tmp_path, target_idx):
    chain = HoloChain(tmp_path / "chain.jsonl")
    with pytest.raises(ValueError, match="positive integer"):
        lookup_claim(chain, target_idx)
