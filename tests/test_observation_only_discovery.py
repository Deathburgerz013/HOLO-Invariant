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


def test_observation_only_next_condition():
    observations = [{"x": 0, "y": 0, "result": 0}]
    raw = json.dumps({"observations": observations}).encode()
    result = envpath_fact_check.propose_observed_condition(raw, window={"low": 0, "high": 2})
    proposal = result["proposal"]
    assert result["observations"] == observations
    assert len(proposal["survivors"]) == 62
    assert proposal["ranked"] == 8
    assert proposal["reason"] == "PROPOSED"
    assert (proposal["choice"]["x"], proposal["choice"]["y"]) == (1, 2)
    assert proposal["choice"]["separated"] == 1459
    assert proposal["choice"]["predictions"]["x+y"] == "3"
    assert proposal["choice"]["predictions"]["x*y"] == "2"
    assert "expected" not in proposal["choice"]
    assert result["accepted"] is False
    assert result["truth_claimed"] is False
    assert result["write_authority"] == "NONE"
    assert result["execution_authority"] == "NONE"


def _propose_observations(rows, low=0, high=2):
    return envpath_fact_check.propose_observed_condition(
        json.dumps({"observations": rows}).encode(), window={"low": low, "high": high})


def test_proposal_excludes_exact_observed_pairs():
    rows = [{"x": 0, "y": 0, "result": 0}, {"x": 2, "y": 2, "result": 0}]
    proposal = _propose_observations(rows)["proposal"]
    assert proposal["ranked"] == 7
    choice = proposal["choice"]
    assert (choice["x"], choice["y"]) not in {(0, 0), (2, 2)}


def test_proposal_reports_no_new_inputs():
    proposal = _propose_observations([{"x": 0, "y": 0, "result": 0}], 0, 0)["proposal"]
    assert proposal["reason"] == "NO_NEW_INPUTS"
    assert proposal["ranked"] == 0
    assert proposal["choice"] is None


def test_proposal_preserves_indistinguishable_expressions():
    rows = [{"x": 0, "y": 0, "result": 0}, {"x": 0, "y": 1, "result": 1},
            {"x": 1, "y": 1, "result": 2}]
    proposal = _propose_observations(rows)["proposal"]
    assert set(proposal["survivors"]) == {"x+y", "y+x"}
    assert proposal["reason"] == "NO_DISTINCTION"
    assert proposal["ranked"] == 6
    assert proposal["choice"] is None


def test_proposal_reports_exhaustion_without_inventing_candidate():
    result = _propose_observations([{"x": 0, "y": 0, "result": 100}])
    assert result["exhausted"] is True
    assert result["proposal"]["survivors"] == []
    assert result["proposal"]["reason"] == "TOO_FEW_SURVIVORS"
    assert result["proposal"]["choice"] is None


def test_new_observation_reduces_survivors_without_target():
    rows = [{"x": 0, "y": 0, "result": 0}]
    before = _propose_observations(rows)
    choice = before["proposal"]["choice"]
    rows = rows + [{"x": choice["x"], "y": choice["y"], "result": 3}]
    after = _propose_observations(rows)
    assert set(after["proposal"]["survivors"]) < set(before["proposal"]["survivors"])
    assert "x+y" in after["proposal"]["survivors"]
    assert "x*y" not in after["proposal"]["survivors"]
    assert len(before["observations"]) == 1
    assert len(after["observations"]) == 2
    assert before["input_sha256"] != after["input_sha256"]


def test_proposal_rejects_invalid_windows():
    import pytest
    raw = json.dumps({"observations": [{"x": 0, "y": 0, "result": 0}]}).encode()
    for window in (None, [], {}, {"low": True, "high": 2},
                   {"low": 2, "high": 1}, {"low": 0, "high": 11},
                   {"low": -10000, "high": -9999},
                   {"low": 0, "high": 2, "target": "x+y"}):
        with pytest.raises(ValueError):
            envpath_fact_check.propose_observed_condition(raw, window=window)
