"""Finite arithmetic counterexamples for operator-supplied interpretations."""
import json
import re

from holosim.ai_calculator import calculate_expression


def _object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate field")
    return data


def _rule(value):
    if (type(value) is not str or not re.fullmatch(r"[xy0-9 +()*-]{1,48}", value)
            or "**" in value or not value.strip()):
        raise ValueError("Invalid rule")
    return value.strip()


def _evaluate(rule, x, y):
    receipt = calculate_expression(rule, {"x": x, "y": y})
    result = receipt["exact_result"]
    if result["denominator"] != "1":
        raise ValueError("Integer arithmetic required")
    return result["numerator"]


def fact_check(raw: bytes) -> dict:
    """Recompute all active cases. Never trust client verdicts or expected values."""
    if len(raw) > 8192:
        raise ValueError("Oversized check")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
    if type(data) is not dict or set(data) != {"target", "rules", "cases"}:
        raise ValueError("Invalid fields")
    target = _rule(data["target"])
    rules, cases = data["rules"], data["cases"]
    if type(rules) is not list or not 1 <= len(rules) <= 6:
        raise ValueError("Invalid candidate count")
    rules = [_rule(rule) for rule in rules]
    if len(set(rules)) != len(rules):
        raise ValueError("Duplicate rule")
    if type(cases) is not list or not 1 <= len(cases) <= 12:
        raise ValueError("Invalid case count")
    seen = set()
    active = []
    for case in cases:
        if type(case) is not dict or set(case) != {"x", "y", "active"}:
            raise ValueError("Invalid case")
        x, y = case["x"], case["y"]
        if (type(case["active"]) is not bool or
                any(type(n) is not int or abs(n) > 9999 for n in (x, y)) or (x, y) in seen):
            raise ValueError("Invalid or duplicate inputs")
        seen.add((x, y))
        if case["active"]:
            active.append((x, y, _evaluate(target, x, y)))
    if not active:
        # Check syntax even when all observations have been withdrawn.
        for expression in [target, *rules]:
            _evaluate(expression, 0, 0)

    candidates = []
    for rule in rules:
        observations = []
        for x, y, expected in active:
            actual = _evaluate(rule, x, y)
            observations.append({"x": x, "y": y, "expected": expected,
                                 "actual": actual, "differs": actual != expected})
        status = "SURVIVING" if active else "UNRESOLVED"
        if any(row["differs"] for row in observations):
            status = "FALSIFIED"
        candidates.append({"rule": rule, "status": status, "observations": observations})
    return {"target": target, "cases": cases, "candidates": candidates,
            "exhausted": all(c["status"] == "FALSIFIED" for c in candidates),
            "accepted": False, "truth_claimed": False, "premise_status": "NOT_VALIDATED",
            "write_authority": "NONE", "execution_authority": "NONE"}
