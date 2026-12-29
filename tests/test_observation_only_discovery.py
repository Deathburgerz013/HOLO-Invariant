import json

from holosim import envpath_fact_check


def test_discovery_without_declared_target_or_candidates():
    observations = [{"x": 0, "y": 0, "result": 0},
                    {"x": 0, "y": 1, "result": 1},
                    {"x": 1, "y": 1, "result": 2}]
    raw = json.dumps({"observations": observations}).encode("utf-8")
    result = envpath_fact_check.discover_observed_rules(raw)
    statuses = {row["rule"]: row["status"] for row in result["candidates"]}
    assert statuses["x+y"] == "SURVIVING"
    assert statuses["x*y"] == "FALSIFIED"
    assert "target" not in result
    assert result["accepted"] is False
    assert result["truth_claimed"] is False
    assert result["write_authority"] == "NONE"
    assert result["execution_authority"] == "NONE"


def _discover(rows):
    return envpath_fact_check.discover_observed_rules(json.dumps({"observations": rows}).encode())


def test_discovery_preserves_ambiguity():
    result = _discover([{"x": 0, "y": 0, "result": 0}])
    surviving = {c["rule"] for c in result["candidates"] if c["status"] == "SURVIVING"}
    assert {"x+y", "x*y", "x-y"} <= surviving
    assert result["candidate_count"] == len(result["candidates"]) == 154
    assert len({c["rule"] for c in result["candidates"]}) == 154
    assert result["premise_status"] == "NOT_VALIDATED"
    assert not result["exhausted"]


def test_discovery_exhausts_only_bounded_grammar():
    result = _discover([{"x": 0, "y": 0, "result": 100}])
    assert result["exhausted"] is True
    assert all(c["status"] == "FALSIFIED" for c in result["candidates"])
    assert result["truth_claimed"] is False


def test_discovery_determinism_and_byte_binding():
    import hashlib
    data = {"observations": [{"x": 1, "y": 2, "result": 3}]}
    raw = json.dumps(data).encode()
    alternate = json.dumps(data, separators=(",", ":")).encode()
    first = envpath_fact_check.discover_observed_rules(raw)
    second = envpath_fact_check.discover_observed_rules(alternate)
    assert first == envpath_fact_check.discover_observed_rules(raw)
    assert first["input_sha256"] == hashlib.sha256(raw).hexdigest()
    assert second["input_sha256"] == hashlib.sha256(alternate).hexdigest()
    assert first["input_sha256"] != second["input_sha256"]
    assert first["candidates"] == second["candidates"]


def test_discovery_preserves_all_counterexamples():
    result = _discover([{"x": 0, "y": 1, "result": 1}, {"x": 1, "y": 1, "result": 2}])
    row = next(c for c in result["candidates"] if c["rule"] == "x*y")
    assert row["mismatches"] == 2
    assert row["first"] == {"x": 0, "y": 1, "expected": "1", "actual": "0"}
    assert row["differences"] == [row["first"], {"x": 1, "y": 1, "expected": "2", "actual": "1"}]


def test_discovery_rejects_invalid_observations():
    import pytest
    invalid = [None, b"", b"x" * 8193, b"not json",
               b"{\"observations\":[],\"observations\":[]}",
               b"{\"observations\":[],\"target\":\"x+y\"}"]
    for rows in ([], [{"x": True, "y": 0, "result": 0}],
                 [{"x": 0, "y": 0, "result": 0.0}],
                 [{"x": 10000, "y": 0, "result": 0}],
                 [{"x": 0, "y": 0, "result": 100000001}],
                 [{"x": 0, "y": 0, "result": 0}, {"x": 0, "y": 0, "result": 1}],
                 [{"x": 0, "y": 0, "result": 0}] * 13):
        invalid.append(json.dumps({"observations": rows}).encode())
    for raw in invalid:
        with pytest.raises(ValueError):
            envpath_fact_check.discover_observed_rules(raw)
