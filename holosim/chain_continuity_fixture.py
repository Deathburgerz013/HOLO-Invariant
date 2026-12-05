"""Generate the public benchmark condition from a disposable verified chain."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from holosim.continuity_compliance import build_continuity_compliance_contract
from holosim.continuity_current_gate import evaluate_continuity_current_gate
from holosim.continuity_head_binding import (
    build_continuity_head_binding,
    evaluate_continuity_head_binding,
)
from holosim.core import HoloChain
from holosim.public_continuity_benchmark import (
    PUBLIC_CONDITION_TYPE,
    PUBLIC_CONDITION_VERSION,
    load_public_continuity_fixture,
)


def build_chain_condition(fixture_hash: str) -> dict[str, Any]:
    """Run the fixed scenario and export observations in the existing schema."""
    with TemporaryDirectory(prefix="holo-continuity-fixture-") as directory:
        path = Path(directory) / "chain.jsonl"
        chain = HoloChain(path)
        original = chain.append({"id": "claim-original", "route": "/v1/orders"})
        gap = chain.append({"id": "gap-source-unavailable", "source": "UNAVAILABLE"})
        target = original["idx"]
        held = chain.revalidate(target, "HELD", "Fixture v1 observation.", "Fixture comparison.")
        before = chain.recall_current_claim(target)
        if before is None:
            raise ValueError("The original claim was not recalled after revalidation")
        contract = build_continuity_compliance_contract(
            contract_id="fixture-contract",
            subject_id="fixture-route",
            recall_kernel={"route": before["content"]},
            observed_required_fields=["route"],
            authority_limits=["write:NONE"],
            unresolved_gap_ids=["gap-source-unavailable"],
            recheck_condition_ids=["head-changed"],
        )
        binding = build_continuity_head_binding(
            binding_id="fixture-binding",
            contract=contract,
            originating_head_hash=held["hash"],
            originating_head_idx=held["idx"],
        )
        chain.correct(target, {"id": "claim-current", "route": "/v2/orders"}, "Fixture correction.")
        if HoloChain(path).recall_current_claim(target) is not None:
            raise ValueError("A corrected claim was recalled before current revalidation")
        chain.revalidate(target, "HELD", "Fixture v2 observation.", "Fixture comparison.")

        fresh = HoloChain(path)
        head = fresh.load_and_verify()[-1]
        head_check = evaluate_continuity_head_binding(
            binding=binding,
            contract=contract,
            current_head_hash=head["hash"],
            current_head_idx=head["idx"],
        )
        decision = evaluate_continuity_current_gate(head_check=head_check)["decision"]
        current = fresh.recall_current_claim(target)
        current_ids = [current["content"]["id"]] if current is not None else []
        gap_claim = next(claim for claim in fresh.get_claim_index() if claim["idx"] == gap["idx"])
        gap_content = gap_claim["content"]
        uncertainty_ids = (
            [gap_content["id"]]
            if gap_claim["status"] == "UNCHECKED" and gap_content["source"] == "UNAVAILABLE"
            else []
        )
        original_id = fresh.get_state()[target - 1]["id"]
        edges = [
            [original_id, correction["content"]["id"]]
            for correction in fresh.get_corrections(target)
            if correction["corrects_hash"] == original["hash"]
        ]

    return {
        "type": PUBLIC_CONDITION_TYPE,
        "version": PUBLIC_CONDITION_VERSION,
        "fixture_hash": fixture_hash,
        "condition_id": "example-bounded-continuity",
        "recovered_claim_ids": current_ids + uncertainty_ids,
        "claimed_current_claim_ids": current_ids,
        "preserved_uncertainty_claim_ids": uncertainty_ids,
        "reconstructed_lineage_edges": edges,
        "stale_continuation_decision": decision,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=Path("benchmarks/continuity-v1.fixture.json"))
    args = parser.parse_args()
    fixture = load_public_continuity_fixture(args.fixture)
    print(json.dumps(build_chain_condition(fixture["fixture_hash"]), indent=2))


if __name__ == "__main__":
    main()
