"""Finite arithmetic counterexamples for operator-supplied interpretations."""
from itertools import combinations, product
import json
import hashlib
from datetime import datetime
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


def _interval(low, high):
    if (type(low) is not int or type(high) is not int or
            not -9999 <= low <= high <= 9999 or high - low > 10):
        raise ValueError("Invalid discovery interval")
    return range(low, high + 1)


def _discover(target, rules, low, high, *, trace=False):
    """Scan the whole square in ascending x, then y, even after a mismatch."""
    domain = _interval(low, high)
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


def _propose(scan, window, *, known=None):
    """Rank survivor predictions outside this scan without consulting target outputs there."""
    if type(window) is not dict or set(window) != {"low", "high"}:
        raise ValueError("Invalid proposal bounds")
    domain = _interval(window["low"], window["high"])
    known = _square(scan) if known is None else known
    survivors = [c["rule"] for c in scan["candidates"] if c["status"] == "SURVIVING"]
    result = {"window": window, "survivors": survivors, "ranked": 0, "choice": None}
    if len(survivors) < 2:
        return dict(result, reason="TOO_FEW_SURVIVORS")
    best = 0
    for x, y in product(domain, repeat=2):
        if (x, y) in known:
            continue
        predictions = [_evaluate(rule, x, y) for rule in survivors]
        result["ranked"] += 1
        score = sum(a != b for a, b in combinations(predictions, 2))
        if score > best:
            best = score
            result["choice"] = {"x": x, "y": y, "separated": score,
                                "predictions": dict(zip(survivors, predictions))}
    reason = "NO_DISTINCTION" if result["ranked"] else "NO_NEW_INPUTS"
    return dict(result, reason="PROPOSED" if best else reason)


def fact_check(raw: bytes) -> dict:
    """Recompute all active cases. Never trust client verdicts or expected values."""
    if len(raw) > 8192:
        raise ValueError("Oversized check")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
    if type(data) is not dict or set(data) not in (
            {"target", "rules", "cases"}, {"target", "rules", "low", "high"},
            {"target", "rules", "low", "high", "previous"},
            {"target", "rules", "low", "high", "window"}):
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
        if "window" in data:
            scan["proposal"] = _propose(scan, data["window"])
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


def reconstruct_examination(raw: bytes) -> dict:
    """Recompute a bounded, operator-supplied reply checkpoint; never import evidence."""
    if not 0 < len(raw) <= 64 * 1024:
        raise ValueError("Oversized checkpoint")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
    if (type(data) is not dict or set(data) != {"type", "version", "reply", "answer", "checks"}
            or data["type"] != "fact_check_checkpoint" or type(data["version"]) is not int
            or data["version"] != 1 or type(data["reply"]) is not int
            or not 1 <= data["reply"] <= 2**31-1 or type(data["answer"]) is not str
            or type(data["checks"]) is not list or not 1 <= len(data["checks"]) <= 20):
        raise ValueError("Invalid checkpoint")
    data["answer"].encode("utf-8")  # Reject escaped lone surrogates.
    rows = []
    for index, row in enumerate(data["checks"], 1):
        if (type(row) is not dict or set(row) != {"id", "at", "claim", "request", "parent"}
                or type(row["id"]) is not int or row["id"] != index
                or type(row["claim"]) is not str or not 1 <= len(row["claim"]) <= 400
                or row["claim"] != row["claim"].strip()
                or row["claim"] not in data["answer"]
                or type(row["at"]) is not str
                or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z", row["at"])):
            raise ValueError("Invalid checkpoint check")
        datetime.fromisoformat(row["at"].replace("Z", "+00:00"))
        request, parent = row["request"], row["parent"]
        if type(request) is not dict or "window" in request:
            raise ValueError("Proposal is not a check")
        result = fact_check(json.dumps(request, ensure_ascii=True).encode("utf-8"))
        if parent is None:
            if "previous" in request or any(not c["active"] for c in result.get("cases", [])):
                raise ValueError("Missing revision parent")
        else:
            if (type(parent) is not dict or set(parent) not in (
                    {"id", "kind"}, {"id", "kind", "window"})
                    or type(parent["id"]) is not int or not 1 <= parent["id"] < index):
                raise ValueError("Invalid parent")
            source = rows[parent["id"]-1]
            old = source["result"]
            if (row["claim"] != source["claim"] or result["target"] != old["target"]
                    or [c["rule"] for c in result["candidates"]] != [c["rule"] for c in old["candidates"]]):
                raise ValueError("Revision changed claim or rules")
            kind = parent["kind"]
            if kind == "square" and set(parent) == {"id", "kind"}:
                if ("low" not in old or request.get("previous") != {"low": old["low"], "high": old["high"]}):
                    raise ValueError("Invalid square revision")
            elif kind == "toggle" and set(parent) == {"id", "kind"}:
                before, after = old.get("cases"), result.get("cases")
                if (not before or not after or len(before) != len(after)
                        or [(c["x"], c["y"]) for c in before] != [(c["x"], c["y"]) for c in after]
                        or sum(a["active"] != b["active"] for a, b in zip(before, after)) != 1):
                    raise ValueError("Invalid input revision")
            elif kind == "proposal" and set(parent) == {"id", "kind", "window"}:
                if "low" not in old:
                    raise ValueError("Invalid proposal source")
                choice = _propose(old, parent["window"])["choice"]
                if not choice or result.get("cases") != [{"x": choice["x"], "y": choice["y"], "active": True}]:
                    raise ValueError("Invalid proposed input")
            else:
                raise ValueError("Unknown revision kind")
        rows.append({**row, "result": result})
    return {"type": data["type"], "version": 1, "reply": data["reply"],
            "answer": data["answer"], "checks": rows,
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "accepted": False, "truth_claimed": False, "premise_status": "NOT_VALIDATED",
            "write_authority": "NONE", "execution_authority": "NONE"}


def discover_observed_rules(raw: bytes) -> dict:
    """Discover bounded arithmetic candidates from supplied observations."""
    if type(raw) is not bytes or not 0 < len(raw) <= 8192:
        raise ValueError("Invalid observation bytes")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
    except RecursionError as exc:
        raise ValueError("Invalid observation structure") from exc
    if type(data) is not dict or set(data) != {"observations"}:
        raise ValueError("Invalid fields")
    observations = data["observations"]
    if type(observations) is not list or not 1 <= len(observations) <= 12:
        raise ValueError("Invalid observation count")
    seen = set()
    for row in observations:
        if type(row) is not dict or set(row) != {"x", "y", "result"}:
            raise ValueError("Invalid observation")
        x, y, value = row["x"], row["y"], row["result"]
        if (type(x) is not int or type(y) is not int or type(value) is not int
                or abs(x) > 9999 or abs(y) > 9999
                or abs(value) > 100000000 or (x, y) in seen):
            raise ValueError("Invalid or duplicate observation")
        seen.add((x, y))
    atoms = ("x", "y", "-2", "-1", "0", "1", "2")
    operators = ("+", "-", "*")
    rules = [*atoms, *(a + op + b for a in atoms for op in operators for b in atoms)]
    candidates = []
    for rule in rules:
        differences = []
        for row in observations:
            actual = _evaluate(rule, row["x"], row["y"])
            expected = str(row["result"])
            if actual != expected:
                differences.append({"x": row["x"], "y": row["y"],
                                    "expected": expected, "actual": actual})
        candidates.append({"rule": rule,
                           "status": "FALSIFIED" if differences else "SURVIVING",
                           "mismatches": len(differences),
                           "first": differences[0] if differences else None,
                           "differences": differences})
    return {"type": "bounded_observation_discovery", "version": 1,
            "input_sha256": hashlib.sha256(raw).hexdigest(),
            "observations": observations,
            "candidate_space": {"atoms": list(atoms), "operators": list(operators),
                                "maximum_binary_operations": 1},
            "candidate_count": len(candidates), "candidates": candidates,
            "exhausted": all(c["status"] == "FALSIFIED" for c in candidates),
            "premise_status": "NOT_VALIDATED",
            "accepted": False, "truth_claimed": False,
            "write_authority": "NONE", "execution_authority": "NONE"}


def propose_observed_condition(raw: bytes, *, window: dict) -> dict:
    """Rank unobserved inputs without obtaining their actual outcomes."""
    result = discover_observed_rules(raw)
    known = {(row["x"], row["y"]) for row in result["observations"]}
    proposal = _propose(result, window, known=known)
    proposal["window"] = dict(proposal["window"])
    return {**result, "type": "bounded_observation_condition_proposal",
            "proposal": proposal}
