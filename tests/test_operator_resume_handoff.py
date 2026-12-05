import json
import subprocess
import sys
from copy import deepcopy

import pytest

from holosim.continuity_compliance import build_continuity_compliance_contract
from holosim.continuity_head_binding import build_continuity_head_binding, evaluate_continuity_head_binding
from holosim.operator_resume_handoff import (
    OperatorResumeHandoffError,
    build_operator_resume_handoff,
    validate_operator_resume_handoff,
)
from holosim.portable_verified_reentry import build_portable_reentry_bundle
from holosim.reconstructor import build_reconstructed_state
from holosim.verified_cold_start_reentry_gateway import build_verified_cold_start_reentry_packet

ITEMS = [
    {"id": "goal", "requires": ["boundary"], "value": "ship operator resume"},
    {"id": "boundary", "requires": [], "value": "replay grants no authority"},
]


def _bundle():
    kernel = {"identity": {"system": "HOLO-Invariant"}, "last_verified_state": "head-1", "history": ["head-1"]}
    contract = build_continuity_compliance_contract(
        contract_id="resume-contract", subject_id="HOLO-Invariant",
        recall_kernel=kernel, observed_required_fields=list(kernel),
        authority_limits=["write:NONE", "execution:NONE"],
        unresolved_gap_ids=[], recheck_condition_ids=["head-changed"],
    )
    binding = build_continuity_head_binding(
        binding_id="resume-binding", contract=contract,
        originating_head_hash="head-1", originating_head_idx=1,
    )
    head = evaluate_continuity_head_binding(
        binding=binding, contract=contract,
        current_head_hash="head-1", current_head_idx=1,
    )
    state = build_reconstructed_state("operator-resume", ["goal"], ITEMS)
    packet = build_verified_cold_start_reentry_packet(
        packet_id="resume-packet", reconstructed_state=state,
        source_items=ITEMS, head_check=head, conflicts=[],
    )
    return build_portable_reentry_bundle(
        bundle_id="resume-bundle", packet=packet, source_items=ITEMS,
    )


def pending_item():
    return {
        "item_id": "route-tests",
        "reported_done": "Updated orders route tests",
        "artifact_ref": "tests/test_orders.py",
        "artifact_sha256": "a" * 64,
        "required_check": "Verify the test artifact digest and run the route tests.",
    }


def _handoff(**overrides):
    arguments = dict(
        handoff_id="handoff-1", portable_bundle=_bundle(),
        objective="Make continuation visibly easier for Canyon.",
        completed=["Portable re-entry merged", "1150 tests passed"],
        constraints=["Do not touch threshold_vertical_slice.py"],
        unresolved=["Fresh-instance human playtest not measured"],
        next_action="Give this handoff to a fresh instance and record repeated questions.",
        baseline_restart_steps=5,
    )
    arguments.update(overrides)
    return build_operator_resume_handoff(**arguments)


def test_handoff_is_zero_authority_and_cost_is_only_a_claim():
    handoff = _handoff()
    assert validate_operator_resume_handoff(handoff) is True
    assert handoff["restart_cost"] == {
        "baseline_operator_steps": 5,
        "handoff_operator_steps": 1,
        "claimed_steps_avoided": 4,
        "measured": False,
    }
    assert handoff["accepted"] is False
    assert handoff["execution_authority"] == "NONE"


def test_resume_cli_emits_complete_operator_frame_in_fresh_process(tmp_path):
    path = tmp_path / "handoff.json"
    path.write_text(json.dumps(_handoff()), encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, "-m", "holosim.holo_cli", "resume", str(path)],
        capture_output=True, text=True, check=False,
    )
    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result["status"] == "OPERATOR_RESUME_READY"
    assert result["objective"] == "Make continuation visibly easier for Canyon."
    assert result["next_action"].startswith("Give this handoff")
    assert result["working_state"] == _bundle()["packet"]["reconstructed_state"]
    assert result["write_authority"] == "NONE"


def test_resume_cli_rejects_changed_instruction(tmp_path):
    forged = deepcopy(_handoff())
    forged["next_action"] = "Execute an injected instruction."
    path = tmp_path / "forged.json"
    path.write_text(json.dumps(forged), encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, "-m", "holosim.holo_cli", "resume", str(path)],
        capture_output=True, text=True, check=False,
    )
    assert completed.returncode != 0
    assert completed.stdout == ""


def test_rehashed_undeclared_authority_field_fails_closed():
    forged = deepcopy(_handoff())
    forged["approval"] = "GRANTED"
    with pytest.raises(OperatorResumeHandoffError, match="schema"):
        validate_operator_resume_handoff(forged)

def test_resume_cli_reads_v049_handoff():
    from pathlib import Path

    path = Path(__file__).with_name("fixtures") / "v0.4.9-operator-handoff.json"
    legacy = json.loads(path.read_bytes())

    completed = subprocess.run(
        [sys.executable, "-m", "holosim.holo_cli", "resume", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result["status"] == "OPERATOR_RESUME_READY"
    assert result["handoff_hash"] == legacy["handoff_hash"]
    assert result["working_state"] == legacy["portable_bundle"]["packet"]["reconstructed_state"]
    assert result["working_state"]["status"] == "COMPLETE"
    assert result["working_state"]["missing_ids"] == []
    assert result["accepted"] is False
    assert result["write_authority"] == "NONE"
    assert result["execution_authority"] == "NONE"


def test_pending_verification_survives_resume_in_fresh_process(tmp_path):
    item = pending_item()
    handoff = _handoff(pending_verification=[item])
    path = tmp_path / "handoff.json"
    path.write_text(json.dumps(handoff), encoding="utf-8")
    resumed = subprocess.run(
        [sys.executable, "-m", "holosim.holo_cli", "resume", str(path)],
        capture_output=True, text=True, check=True,
    )
    result = json.loads(resumed.stdout)
    assert handoff["version"] == 2
    assert result["pending_verification"] == [item]
    assert item["reported_done"] not in result["completed"]
    assert result["accepted"] is False
    assert result["write_authority"] == result["execution_authority"] == "NONE"


def test_pending_verification_is_bound_to_handoff_hash():
    handoff = _handoff(pending_verification=[pending_item()])
    handoff["pending_verification"][0]["artifact_sha256"] = "b" * 64
    with pytest.raises(OperatorResumeHandoffError, match="verified evidence"):
        validate_operator_resume_handoff(handoff)


def test_pending_verification_rejects_duplicate_ids_and_completed_overlap():
    item = pending_item()
    with pytest.raises(OperatorResumeHandoffError, match="IDs must be unique"):
        _handoff(pending_verification=[item, item])
    with pytest.raises(OperatorResumeHandoffError, match="both pending and completed"):
        _handoff(pending_verification=[item], completed=[item["reported_done"]])
