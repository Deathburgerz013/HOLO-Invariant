"""Look up recorded claims in a single verified HoloChain snapshot."""

from __future__ import annotations

from typing import Any

from holosim.core import HoloChain


def lookup_claim(chain: HoloChain, target_idx: int) -> dict[str, Any]:
    """Return one effective claim with its recorded status and lineage.

    The source hash describes the observed snapshot. A later append may
    change the claim's recorded status. Integrity errors propagate to the
    caller before a lookup result can be returned.
    """
    if not isinstance(chain, HoloChain):
        raise TypeError("chain must be a HoloChain")
    if type(target_idx) is not int or target_idx < 1:
        raise ValueError("target_idx must be a positive integer")

    snapshot = chain._load_verified_snapshot()
    claim = None
    source = {"root_hash": None, "total_entries": 0}
    if snapshot.entries:
        admission = chain._admit_verified_entries(snapshot)
        source = admission["source"]
        claim = next(
            (record for record in admission["claims"] if record["idx"] == target_idx),
            None,
        )

    return {
        "decision": "FOUND" if claim is not None else "NOT_FOUND",
        "target_idx": target_idx,
        "source": source,
        "claim": claim,
        "truth_claimed": False,
        "accepted": False,
        "write_authority": "NONE",
        "execution_authority": "NONE",
    }
