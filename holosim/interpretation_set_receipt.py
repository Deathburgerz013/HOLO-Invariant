"""Immutable, non-authoritative interpretation-set receipts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence


@dataclass(frozen=True)
class InterpretationSetReceipt:
    """
    Preserve surviving interpretations without allowing rank-only collapse.

    Membership may shrink only through an explicit subtraction receipt whose
    evidence receipt hash is present in the supplied verified evidence set.

    Justification notices document reasoning and provenance. They do not,
    by themselves, mutate the interpretation set.
    """

    observation_id: str
    prior_set: Sequence[str]
    ranks: Mapping[str, float]
    subtract_receipts: Sequence[Mapping[str, Any]]
    justification_notices: Sequence[Mapping[str, Any]] = ()
    evidence_receipt_hashes: Sequence[str] = ()

    def _subtraction_evidence(self, prior):
        known_evidence = set(self.evidence_receipt_hashes)
        eliminated = {}

        for receipt in self.subtract_receipts:
            member = receipt.get("member")
            evidence_hash = receipt.get("evidence_receipt_hash")
            if member not in prior:
                continue
            if not isinstance(evidence_hash, str):
                continue
            if evidence_hash not in known_evidence:
                continue
            eliminated.setdefault(member, set()).add(evidence_hash)

        return eliminated

    @property
    def current_set(self) -> tuple[str, ...]:
        prior = tuple(self.prior_set)
        eliminated = self._subtraction_evidence(prior)
        return tuple(member for member in prior if member not in eliminated)

    @staticmethod
    def _partition_ids(values, label):
        if type(values) not in (list, tuple) or len(values) > 10000:
            raise ValueError(f"invalid {label}")
        if any(type(v) is not str or not v.strip() or len(v) > 4096 or "\x00" in v for v in values):
            raise ValueError(f"invalid {label} identity")
        if len(set(values)) != len(values):
            raise ValueError(f"duplicate {label} identity")
        return set(values)

    def membership_partition(self, *, universe: Sequence[str]) -> dict[str, Any]:
        """Partition declared identities relative to supplied interpretation evidence."""
        self._partition_ids([self.observation_id], "observation")
        scope = self._partition_ids(universe, "universe")
        prior = self._partition_ids(self.prior_set, "prior set")
        if not prior <= scope:
            raise ValueError("prior set exceeds declared universe")
        eliminated = self._subtraction_evidence(tuple(self.prior_set))
        nonmembers = set(eliminated)
        members = prior - nonmembers
        unresolved = scope - prior
        statuses = {record_id: ("MEMBER" if record_id in members else
                    "NONMEMBER" if record_id in nonmembers else "UNRESOLVED")
                    for record_id in sorted(scope)}
        return {
            "type": "bounded_interpretation_membership_partition",
            "version": 1,
            "observation_id": self.observation_id,
            "universe": sorted(scope),
            "prior_set": sorted(prior),
            "members": sorted(members),
            "nonmembers": sorted(nonmembers),
            "unresolved": sorted(unresolved),
            "record_status": statuses,
            "subtraction_evidence": {k: sorted(eliminated[k]) for k in sorted(eliminated)},
            "accepted": False,
            "truth_claimed": False,
            "write_authority": "NONE",
            "execution_authority": "NONE",
        }

    def verify_membership_partition(self, *, universe: Sequence[str], partition: Any) -> bool:
        """Recheck a supplied partition without granting truth or authority."""
        def exact(expected, supplied):
            if type(expected) is not type(supplied):
                return False
            if type(expected) is dict:
                return (all(type(k) is str for k in supplied)
                        and expected.keys() == supplied.keys()
                        and all(exact(value, supplied[key]) for key, value in expected.items()))
            if type(expected) is list:
                return (len(expected) == len(supplied)
                        and all(exact(a, b) for a, b in zip(expected, supplied)))
            return expected == supplied

        try:
            expected = self.membership_partition(universe=universe)
            return exact(expected, partition)
        except (ValueError, TypeError, AttributeError, RecursionError):
            return False
