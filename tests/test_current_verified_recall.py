import pytest

from holosim.core import HoloChain


def test_recall_withholds_unchecked_missing_and_superseded_claims(tmp_path):
    path = tmp_path / "chain.jsonl"
    chain = HoloChain(path)
    original = chain.append("original")
    idx = original["idx"]
    assert chain.recall_current_claim(idx) is None
    assert chain.recall_current_claim(idx + 1) is None

    chain.revalidate(idx, "HELD", "fixture evidence", "fixture check")
    assert chain.recall_current_claim(idx)["content"] == "original"

    chain.correct(idx, "replacement", "fixture correction")
    fresh = HoloChain(path)
    assert fresh.get_state()[idx - 1] == "original"
    assert fresh.get_claim_index()[0]["status"] == "STALE"
    assert fresh.recall_current_claim(idx) is None

    receipt = chain.revalidate(idx, "HELD", "new fixture evidence", "fixture check")
    recalled = HoloChain(path).recall_current_claim(idx)
    assert recalled["content"] == "replacement"
    assert recalled["revalidated_by"] == receipt["idx"]


@pytest.mark.parametrize("outcome", ["FAILED", "REVISED", "UNAVAILABLE"])
def test_latest_applicable_non_held_receipt_withholds_claim(tmp_path, outcome):
    chain = HoloChain(tmp_path / "chain.jsonl")
    idx = chain.append("claim")["idx"]
    chain.revalidate(idx, "HELD", "initial fixture evidence", "fixture check")
    chain.revalidate(idx, outcome, "later fixture evidence", "fixture check")
    assert chain.recall_current_claim(idx) is None


def test_returning_to_original_content_does_not_revive_receipt(tmp_path):
    chain = HoloChain(tmp_path / "chain.jsonl")
    idx = chain.append("original")["idx"]
    chain.revalidate(idx, "HELD", "fixture evidence", "fixture check")
    chain.correct(idx, "replacement", "fixture correction")
    chain.correct(idx, "original", "fixture restores original bytes")
    assert chain.get_claim_index()[0]["content"] == "original"
    assert chain.recall_current_claim(idx) is None
