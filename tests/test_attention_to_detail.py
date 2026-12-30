from holosim.canonical import stable_hash
from holosim.invariant_reflection import (
    build_invariant_reflection_receipt,
    verify_invariant_reflection_receipt,
)


def test_distinct_residual_locations_are_preserved():
    before = {"a.b": 1, "a": {"b": 1}}
    after = {"a.b": 2, "a": {"b": 2}}
    prior = {"type": "control"}
    prior["receipt_hash"] = stable_hash(prior)
    receipt = build_invariant_reflection_receipt(
        reflection_id="attention-to-detail",
        prior_receipt=prior,
        invariant_id="control",
        invariant_state=before,
        reflected_state=after,
        evidence_status="VERIFIED",
        receipt_version=2,
    )
    assert receipt["version"] == 2
    assert len(receipt["residual_paths"]) == 2
    assert {tuple(path) for path in receipt["residual_paths"]} == {("a.b",), ("a", "b")}
    assert verify_invariant_reflection_receipt(
        receipt, invariant_state=before, reflected_state=after)
    assert receipt["accepted"] is False
    assert receipt["truth_claimed"] is False
    assert receipt["write_authority"] == "NONE"
    assert receipt["execution_authority"] == "NONE"


def _reflect(before, after, version=2, status="VERIFIED"):
    prior = {"type": "control"}
    prior["receipt_hash"] = stable_hash(prior)
    return build_invariant_reflection_receipt(
        reflection_id="detail-control", prior_receipt=prior,
        invariant_id="control", invariant_state=before, reflected_state=after,
        evidence_status=status, receipt_version=version)


def test_typed_paths_preserve_punctuation():
    before = {"a[0]": 1, "a": [1], "0": 1, "": 1, "$root": 1, "x/y": 1}
    after = {"a[0]": 2, "a": [2], "0": 2, "": 2, "$root": 2, "x/y": 2}
    receipt = _reflect(before, after)
    assert {tuple(p) for p in receipt["residual_paths"]} == {
        ("a[0]",), ("a", 0), ("0",), ("",), ("$root",), ("x/y",)}
    assert verify_invariant_reflection_receipt(receipt, invariant_state=before, reflected_state=after)


def test_root_location_is_not_literal_key():
    assert _reflect(1, 2)["residual_paths"] == [[]]
    assert _reflect({"$root": 1}, {"$root": 2})["residual_paths"] == [["$root"]]


def test_empty_parent_key_is_not_discarded():
    before = {"": {"x": 1}, "x": 1}
    after = {"": {"x": 2}, "x": 2}
    assert _reflect(before, after)["residual_paths"] == [["", "x"], ["x"]]


def test_typed_paths_distinguish_missing_and_null_in_both_directions():
    before = {"removed": None, "same": None, "array": [0]}
    after = {"added": None, "same": None, "array": [0, None]}
    forward = _reflect(before, after)
    reverse = _reflect(after, before)
    assert forward["residual_paths"] == reverse["residual_paths"] == [["added"], ["array", 1], ["removed"]]
    assert forward["invariant_hash"] == reverse["reflected_state_hash"]
    assert forward["reflected_state_hash"] == reverse["invariant_hash"]
    assert forward["receipt_hash"] != reverse["receipt_hash"]


def test_typed_paths_preserve_no_difference_and_unknown():
    same = _reflect({"a": 1}, {"a": 1})
    assert same["residual_paths"] == []
    assert same["reflection_status"] == "INVARIANT"
    unknown = _reflect({"a": 1}, None, status="UNVERIFIED")
    assert unknown["residual_paths"] is None
    assert unknown["reflection_status"] == "UNKNOWN"
    assert verify_invariant_reflection_receipt(unknown, invariant_state={"a": 1}, reflected_state=None)


def _rehash_paths(receipt, paths):
    changed = {**receipt, "residual_paths": paths}
    changed["residual_hash"] = stable_hash({
        "invariant_hash": changed["invariant_hash"],
        "reflected_state_hash": changed["reflected_state_hash"],
        "residual_paths": paths})
    changed["receipt_hash"] = stable_hash({k: v for k, v in changed.items() if k != "receipt_hash"})
    return changed


def test_rehashed_omission_fails_source_replay():
    import pytest
    from holosim.invariant_reflection import InvariantReflectionError
    before = {"a.b": 1, "a": {"b": 1}}
    after = {"a.b": 2, "a": {"b": 2}}
    receipt = _reflect(before, after)
    fabricated = _rehash_paths(receipt, [["a", "b"]])
    assert verify_invariant_reflection_receipt(fabricated) is True
    with pytest.raises(InvariantReflectionError, match="residual paths do not match supplied states"):
        verify_invariant_reflection_receipt(fabricated, invariant_state=before, reflected_state=after)


def test_typed_paths_reject_malformed_locations_even_when_rehashed():
    import pytest
    from holosim.invariant_reflection import InvariantReflectionError
    receipt = _reflect({"a": 1}, {"a": 2})
    for paths in (["a"], [[True]], [[-1]], [[1.0]], [[None]],
                  [["a"], ["a"]], [["z"], ["a"]], [["x"] * 11], [[10000]]):
        with pytest.raises(InvariantReflectionError, match="typed residual_paths are invalid"):
            verify_invariant_reflection_receipt(_rehash_paths(receipt, paths))


def test_version_one_remains_compatible():
    before = {"a.b": 1, "a": {"b": 1}}
    after = {"a.b": 2, "a": {"b": 2}}
    legacy = _reflect(before, after, version=1)
    modern = _reflect(before, after)
    assert legacy["version"] == 1
    assert legacy["residual_paths"] == ["a.b"]
    assert len(modern["residual_paths"]) == 2
    assert verify_invariant_reflection_receipt(legacy, invariant_state=before, reflected_state=after)
    assert modern["receipt_hash"] != legacy["receipt_hash"]


def test_invalid_receipt_versions_are_rejected():
    import pytest
    from holosim.invariant_reflection import InvariantReflectionError
    for version in (True, False, 0, 3, 2.0, "2", None):
        with pytest.raises(InvariantReflectionError, match="unsupported receipt version"):
            _reflect(1, 2, version=version)


def test_typed_paths_match_independent_control():
    from copy import deepcopy
    from itertools import combinations
    before = {"a": [0, 0], "a[0]": 0, "x": {"0": 0}, "x.0": 0, "": 0}
    locations = [("a", 0), ("a", 1), ("a[0]",), ("x", "0"), ("x.0",), ("",)]
    checked = 0
    for size in range(len(locations) + 1):
        for selected in combinations(locations, size):
            after = deepcopy(before)
            for path in selected:
                parent = after
                for part in path[:-1]:
                    parent = parent[part]
                parent[path[-1]] = 1
            forward = _reflect(before, after)
            reverse = _reflect(after, before)
            assert {tuple(p) for p in forward["residual_paths"]} == set(selected)
            assert forward["residual_paths"] == reverse["residual_paths"]
            assert verify_invariant_reflection_receipt(forward, invariant_state=before, reflected_state=after)
            checked += 1
    assert checked == 64


def test_typed_paths_cold_process_replay():
    import json
    import subprocess
    import sys
    before = {"a.b": 1, "a": {"b": 1}}
    after = {"a.b": 2, "a": {"b": 2}}
    receipt = _reflect(before, after)
    code = ("import json, sys; "
            "from holosim.invariant_reflection import verify_invariant_reflection_receipt; "
            "d=json.load(sys.stdin); print(json.dumps(verify_invariant_reflection_receipt("
            "d[\"receipt\"], invariant_state=d[\"before\"], reflected_state=d[\"after\"])))")
    def replay(candidate):
        return subprocess.run([sys.executable, "-c", code],
                              input=json.dumps({"receipt": candidate, "before": before, "after": after}),
                              text=True, capture_output=True, timeout=30)
    valid = replay(receipt)
    assert valid.returncode == 0
    assert json.loads(valid.stdout) is True
    invalid = replay(_rehash_paths(receipt, [["a", "b"]]))
    assert invalid.returncode != 0
    assert "residual paths do not match supplied states" in invalid.stderr
