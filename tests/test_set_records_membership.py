from holosim.interpretation_set_receipt import InterpretationSetReceipt


def test_membership_partition_distinguishes_exclusion_from_absence():
    receipt = InterpretationSetReceipt(
        observation_id="control",
        prior_set=["A", "B"],
        ranks={},
        subtract_receipts=[{"member": "B", "evidence_receipt_hash": "fixture-evidence"}],
        evidence_receipt_hashes=["fixture-evidence"],
    )
    result = receipt.membership_partition(universe=["A", "B", "C"])
    assert result["members"] == ["A"]
    assert result["nonmembers"] == ["B"]
    assert result["unresolved"] == ["C"]
    assert result["record_status"] == {
        "A": "MEMBER", "B": "NONMEMBER", "C": "UNRESOLVED"
    }
    assert result["accepted"] is False
    assert result["truth_claimed"] is False
    assert result["write_authority"] == "NONE"
    assert result["execution_authority"] == "NONE"


def _receipt(prior, subtractions=(), evidence=()):
    return InterpretationSetReceipt(
        observation_id="control", prior_set=prior, ranks={"A": 0.9},
        subtract_receipts=subtractions, evidence_receipt_hashes=evidence)


def test_partition_roundtrip():
    receipt = _receipt(["A", "B"], [{"member": "B", "evidence_receipt_hash": "e1"}], ["e1"])
    result = receipt.membership_partition(universe=["C", "B", "A"])
    reconstructed = {}
    for field, status in (("members", "MEMBER"), ("nonmembers", "NONMEMBER"),
                          ("unresolved", "UNRESOLVED")):
        for identity in result[field]:
            assert identity not in reconstructed
            reconstructed[identity] = status
        assert result[field] == sorted(k for k, v in result["record_status"].items() if v == status)
    assert reconstructed == result["record_status"]
    assert sorted(reconstructed) == result["universe"]
    assert sorted(result["members"] + result["nonmembers"]) == result["prior_set"]
    assert result["subtraction_evidence"] == {"B": ["e1"]}


def test_identical_projection_different_membership_history():
    a = _receipt(["A", "B"], [{"member": "B", "evidence_receipt_hash": "e1"}], ["e1"])
    b = _receipt(["A"])
    assert a.current_set == b.current_set
    assert a.membership_partition(universe=["A", "B"])["record_status"]["B"] == "NONMEMBER"
    assert b.membership_partition(universe=["A", "B"])["record_status"]["B"] == "UNRESOLVED"


def test_partition_does_not_eliminate_without_bound_evidence():
    result = _receipt(["A", "B"], [{"member": "B", "evidence_receipt_hash": "unknown"}]).membership_partition(universe=["A", "B", "C"])
    assert result["members"] == ["A", "B"]
    assert result["nonmembers"] == []
    assert result["unresolved"] == ["C"]


def test_partition_preserves_original_subtraction_boundary():
    receipts = [{"member": [], "evidence_receipt_hash": "e1"},
                {"member": "C", "evidence_receipt_hash": "e1"}]
    receipt = _receipt(["A"], receipts, ["e1"])
    assert receipt.current_set == ("A",)
    result = receipt.membership_partition(universe=["A", "C"])
    assert result["members"] == ["A"]
    assert result["nonmembers"] == []
    assert result["unresolved"] == ["C"]


def test_partition_order_independence_and_evidence_preservation():
    rows = [{"member": "B", "evidence_receipt_hash": e} for e in ["e2", "e1", "e2"]]
    a = _receipt(["B", "A"], rows, ["e1", "e2"])
    b = _receipt(["A", "B"], list(reversed(rows)), ["e2", "e1"])
    first = a.membership_partition(universe=["C", "B", "A"])
    second = b.membership_partition(universe=["A", "B", "C"])
    assert first == second
    assert first["subtraction_evidence"] == {"B": ["e1", "e2"]}


def test_partition_rejects_invalid_scope():
    import pytest
    for universe in (None, "A", ["A", "A"], ["A", ""], ["A", True],
                     ["A", "x" * 4097], ["A", "\x00"], ["B"]):
        with pytest.raises(ValueError):
            _receipt(["A"]).membership_partition(universe=universe)
    with pytest.raises(ValueError):
        _receipt(["A", "A"]).membership_partition(universe=["A"])


def test_empty_scope_does_not_claim_completeness():
    result = _receipt([]).membership_partition(universe=[])
    assert result["members"] == result["nonmembers"] == result["unresolved"] == []
    assert result["record_status"] == {}
    assert result["truth_claimed"] is False
    assert result["accepted"] is False


def test_partition_independent_recheck():
    import json
    from copy import deepcopy
    rows = [{"member": "B", "evidence_receipt_hash": "e1"}]
    producer = _receipt(["A", "B"], rows, ["e1"])
    observer = _receipt(["B", "A"], deepcopy(rows), ["e1"])
    universe = ["A", "B", "C"]
    stored = json.loads(json.dumps(producer.membership_partition(universe=universe)))
    assert observer.verify_membership_partition(universe=universe, partition=stored) is True
    altered = deepcopy(stored)
    altered["members"] = ["A", "B"]
    altered["nonmembers"] = []
    altered["record_status"]["B"] = "MEMBER"
    altered["subtraction_evidence"] = {}
    assert observer.verify_membership_partition(universe=universe, partition=altered) is False
    assert observer.verify_membership_partition(universe=["A", "B"], partition=stored) is False
    assert _receipt(["A"]).verify_membership_partition(universe=universe, partition=stored) is False


def test_partition_rejects_tampering():
    from copy import deepcopy
    receipt = _receipt(["A", "B"], [{"member": "B", "evidence_receipt_hash": "e1"}], ["e1"])
    universe = ["A", "B", "C"]
    original = receipt.membership_partition(universe=universe)
    for key, value in (("version", True), ("accepted", 0), ("truth_claimed", True),
                       ("write_authority", "GRANTED"), ("execution_authority", "GRANTED"),
                       ("members", ("A",)), ("subtraction_evidence", {"B": ["e2"]}),
                       ("observation_id", "different"), ("record_status", {"A": "MEMBER"})):
        altered = deepcopy(original)
        altered[key] = value
        assert receipt.verify_membership_partition(universe=universe, partition=altered) is False
    altered = deepcopy(original)
    del altered["unresolved"]
    assert receipt.verify_membership_partition(universe=universe, partition=altered) is False
    altered = {**original, "unexpected": True}
    assert receipt.verify_membership_partition(universe=universe, partition=altered) is False


def test_partition_cold_process_recheck():
    import json
    import subprocess
    import sys
    universe = ["A", "B", "C"]
    source = {"observation_id": "control", "prior_set": ["A", "B"], "ranks": {},
              "subtract_receipts": [{"member": "B", "evidence_receipt_hash": "e1"}],
              "evidence_receipt_hashes": ["e1"]}
    partition = InterpretationSetReceipt(**source).membership_partition(universe=universe)
    payload = json.dumps({"source": source, "universe": universe, "partition": partition})
    code = ("import json, sys; from holosim.interpretation_set_receipt import InterpretationSetReceipt; "
            "d=json.load(sys.stdin); r=InterpretationSetReceipt(**d[\"source\"]); "
            "print(json.dumps(r.verify_membership_partition(universe=d[\"universe\"], partition=d[\"partition\"])))")
    run = subprocess.run([sys.executable, "-c", code], input=payload, text=True,
                         capture_output=True, check=True, timeout=30)
    assert json.loads(run.stdout) is True


def test_partition_rejects_invalid_observation_and_oversized_scope():
    import pytest
    for identity in ("", True, None):
        receipt = InterpretationSetReceipt(identity, ["A"], {}, [])
        with pytest.raises(ValueError):
            receipt.membership_partition(universe=["A"])
    with pytest.raises(ValueError):
        _receipt([]).membership_partition(universe=[str(i) for i in range(10001)])
