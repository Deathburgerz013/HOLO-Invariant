import json

from holosim.math_test_engine import main


def test_catalog_laws_match_all_16_pairs(capsys):
    assert main(["de-morgan"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "BOUNDED_MATCH"
    assert result["variant"] == "catalog"
    assert result["universe"] == [0, 1]
    assert result["accepted"] is False
    assert result["write_authority"] == result["execution_authority"] == "NONE"
    assert result["checks"] == [
        {
            "law": law,
            "cases_checked": 16,
            "mismatches": 0,
            "counterexample": None,
        }
        for law in ("complement_of_union", "complement_of_intersection")
    ]


def test_wrong_union_produces_a_counterexample(capsys):
    assert main(["de-morgan", "--demonstrate-counterexample"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "COUNTEREXAMPLE"
    assert result["variant"] == "union_instead_of_intersection"
    first, second = result["checks"]
    assert first["cases_checked"] == second["cases_checked"] == 16
    assert first["counterexample"] == {"A": [], "B": [0], "left": [1], "right": [0, 1]}
    assert first["mismatches"] > 0
    assert second["mismatches"] == 0
