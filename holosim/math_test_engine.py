"""Run bounded, reproducible checks for entries in the mathematics catalog."""

from __future__ import annotations

import argparse
import json
from itertools import combinations, product
from typing import Any, Callable, Iterable, Sequence

Subset = frozenset[int]
Expression = Callable[[Subset, Subset], Subset]
Pair = tuple[Subset, Subset]


def _compare_expressions(
    cases: Iterable[Pair],
    left: Expression,
    right: Expression,
    *,
    law: str,
) -> dict[str, Any]:
    count = 0
    mismatches = 0
    witness = None
    for a, b in cases:
        count += 1
        left_value, right_value = left(a, b), right(a, b)
        if left_value == right_value:
            continue
        mismatches += 1
        if witness is None:
            witness = {
                "A": sorted(a),
                "B": sorted(b),
                "left": sorted(left_value),
                "right": sorted(right_value),
            }
    return {
        "law": law,
        "cases_checked": count,
        "mismatches": mismatches,
        "counterexample": witness,
    }


def check_de_morgan(*, demonstrate_counterexample: bool = False) -> dict[str, Any]:
    """Compare both catalog identities on all subset pairs of {0, 1}."""
    universe = frozenset({0, 1})
    subsets = [
        frozenset(members)
        for size in range(len(universe) + 1)
        for members in combinations(sorted(universe), size)
    ]

    def union_complement(a: Subset, b: Subset) -> Subset:
        return universe - (a | b)

    def intersection_of_complements(a: Subset, b: Subset) -> Subset:
        return (universe - a) & (universe - b)

    def intersection_complement(a: Subset, b: Subset) -> Subset:
        return universe - (a & b)

    def union_of_complements(a: Subset, b: Subset) -> Subset:
        return (universe - a) | (universe - b)

    # The deliberate variant replaces the first law's right-hand intersection.
    first_rhs = (
        union_of_complements if demonstrate_counterexample else intersection_of_complements
    )
    checks = [
        _compare_expressions(
            product(subsets, repeat=2),
            union_complement,
            first_rhs,
            law="complement_of_union",
        ),
        _compare_expressions(
            product(subsets, repeat=2),
            intersection_complement,
            union_of_complements,
            law="complement_of_intersection",
        ),
    ]
    return {
        "catalog_ref": "docs/Mathematics_Catalog.md#de-morgans-laws",
        "universe": sorted(universe),
        "variant": "union_instead_of_intersection" if demonstrate_counterexample else "catalog",
        "status": "COUNTEREXAMPLE" if any(check["mismatches"] for check in checks) else "BOUNDED_MATCH",
        "checks": checks,
        "accepted": False,
        "write_authority": "NONE",
        "execution_authority": "NONE",
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", choices=("de-morgan",), help="catalog result to check")
    parser.add_argument(
        "--demonstrate-counterexample",
        action="store_true",
        help="replace an intersection with a union to demonstrate a rejected identity",
    )
    args = parser.parse_args(argv)
    result = check_de_morgan(demonstrate_counterexample=args.demonstrate_counterexample)
    print(json.dumps(result, indent=2))
    return int(result["status"] == "COUNTEREXAMPLE")


if __name__ == "__main__":
    raise SystemExit(main())
