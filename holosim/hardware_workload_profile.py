"""Save a validated workload declaration to a new JSON file."""

import argparse
import json
from pathlib import Path

from holosim.hardware_requirements import (
    _FLAGS, _PROFILE_TYPE, _add_budget_flags, _validate_budget,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=Path, help="new profile path")
    _add_budget_flags(parser)
    budget = vars(parser.parse_args())
    target = budget.pop("output")
    try:
        _validate_budget(**budget)
        profile = dict(type=_PROFILE_TYPE, version=1, budget=budget, **_FLAGS)
        raw = (json.dumps(profile, indent=2, sort_keys=True) + "\n").encode("utf-8")
        with target.open("xb") as stream:
            stream.write(raw)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"profile unavailable: {exc}\n")


if __name__ == "__main__":
    main()
