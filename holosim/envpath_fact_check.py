"""Finite arithmetic counterexamples for operator-supplied interpretations."""
from itertools import combinations, product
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


def _discover(target, rules, low, high, *, trace=False):
    """Scan the whole square in ascending x, then y, even after a mismatch."""
    if (type(low) is not int or type(high) is not int or
            not -9999 <= low <= high <= 9999 or high - low > 10):
        raise ValueError("Invalid discovery interval")
    domain = range(low, high + 1)
    candidates = [{"rule": rule, "status": "SURVIVING", "mismatches": 0,
                   "first": None} for rule in rules]
    if trace:
        for item in candidates:
            item["differences"] = []
    comparisons = {(i, j): {"left": rules[i], "right": rules[j], "first": None}
                   for i, j in combinations(range(len(rules)), 2)}
    checked = 0
    for x, y in product(domain, repeat=2):
        expected = _evaluate(target, x, y)
        values = [_evaluate(rule, x, y) for rule in rules]
        for item, value in zip(candidates, values):
            if value != expected:
                item["mismatches"] += 1
                item["status"] = "FALSIFIED"
                witness = {"x": x, "y": y, "expected": expected, "actual": value}
                if trace:
                    item["differences"].append(witness)
                if item["first"] is None:
                    item["first"] = witness
        for (i, j), pair in comparisons.items():
            if pair["first"] is None and values[i] != values[j]:
                pair["first"] = {"x": x, "y": y, "left": values[i], "right": values[j]}
        checked += 1
    return {"low": low, "high": high, "checked": checked, "total": len(domain)**2,
            "candidates": candidates, "comparisons": list(comparisons.values())}


def _square(scan):
    return set(product(range(scan["low"], scan["high"] + 1), repeat=2))


def _reexamine(target, rules, data):
    """Hold the arithmetic fixed. Only the selected input domain can change."""
    prior = data["previous"]
    if type(prior) is not dict or set(prior) != {"low", "high"}:
        raise ValueError("Invalid previous bounds")
    before = _discover(target, rules, prior["low"], prior["high"], trace=True)
    after = _discover(target, rules, data["low"], data["high"], trace=True)
    old, new = _square(before), _square(after)
    added, removed = new - old, old - new
    transitions = []
    for left, right in zip(before["candidates"], after["candidates"]):
        lost = [w for w in left.pop("differences") if (w["x"], w["y"]) in removed]
        found = [w for w in right.pop("differences") if (w["x"], w["y"]) in added]
        transitions.append({"rule": left["rule"], "before": left["status"],
                            "after": right["status"], "added_mismatches": found,
                            "removed_mismatches": lost})
    after["change"] = {
        "previous": before, "added": sorted(added), "removed": sorted(removed),
        "shared_count": len(old & new), "transitions": transitions,
    }
    return after


def fact_check(raw: bytes) -> dict:
    """Recompute all active cases. Never trust client verdicts or expected values."""
    if len(raw) > 8192:
        raise ValueError("Oversized check")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
    if type(data) is not dict or set(data) not in (
            {"target", "rules", "cases"}, {"target", "rules", "low", "high"},
            {"target", "rules", "low", "high", "previous"}):
        raise ValueError("Invalid fields")
    target = _rule(data["target"])
    rules = data["rules"]
    if type(rules) is not list or not 1 <= len(rules) <= 6:
        raise ValueError("Invalid candidate count")
    rules = [_rule(rule) for rule in rules]
    if len(set(rules)) != len(rules):
        raise ValueError("Duplicate rule")
    if "previous" in data:
        return _report(target, _reexamine(target, rules, data))
    if "low" in data:
        scan = _discover(target, rules, data["low"], data["high"])
        return _report(target, scan)
    cases = data["cases"]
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
    return _report(target, {"cases": cases, "candidates": candidates})


def _report(target, result):
    candidates = result["candidates"]
    return {"target": target, **result,
            "exhausted": all(c["status"] == "FALSIFIED" for c in candidates),
            "accepted": False, "truth_claimed": False, "premise_status": "NOT_VALIDATED",
            "write_authority": "NONE", "execution_authority": "NONE"}
