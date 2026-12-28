"""Direct H-Stack evaluation through the established INV semantics."""

import hashlib
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from holosim.h_stack import (
    HStackError,
    MAX_ARTIFACT_BYTES,
    MAX_OPERAND,
    MAX_TRANSITIONS,
    MIN_OPERAND,
    compile_source,
    execute_program,
)
from holosim.inv_receipt_serialization import receipt_from_data, receipt_to_data
from holosim.inv_runtime import InvariantViolation, verify_transition_receipt
from holosim.inv_source import execute_sequence

SOURCE = "state 5\ninvariant state >= 0\ntransition subtract 2\ntransition subtract 10\ntransition 7\n"


class HStackExecutionTests(unittest.TestCase):
    def test_direct_execution_matches_native_decisions_and_receipts(self):
        artifact = compile_source(SOURCE)
        result = execute_program(artifact)
        self.assertEqual(result, execute_sequence(SOURCE))
        self.assertEqual(result.final_state, 7)
        self.assertEqual([r.accepted for r in result.receipts], [True, False, True])
        self.assertEqual([r.resulting_state for r in result.receipts], [3, 3, 7])
        self.assertTrue(all(verify_transition_receipt(r) for r in result.receipts))

    def test_execution_neither_decompiles_nor_parses_source(self):
        artifact = compile_source(SOURCE)
        expected = execute_sequence(SOURCE)
        with (
            patch("holosim.h_stack.decompile_program", side_effect=AssertionError("decompile forbidden")),
            patch("holosim.h_stack.compile_source", side_effect=AssertionError("compile forbidden")),
            patch("holosim.h_stack.parse_sequence", side_effect=AssertionError("parse forbidden")),
            patch("holosim.inv_source.parse_sequence", side_effect=AssertionError("source parse forbidden")),
        ):
            self.assertEqual(execute_program(artifact), expected)

    def test_whole_artifact_validation_precedes_any_transition(self):
        valid = compile_source(SOURCE)
        malformed = [
            b"",
            b"x" * (MAX_ARTIFACT_BYTES + 1),
            valid.rstrip(),
            valid.replace(b'"version":1', b'"version":true'),
            valid.replace(b'"version":1', b'"version":1,"version":1'),
            valid.replace(b'["REPLACE",7]', b'["CALL",7]'),
            valid.replace(b'["REPLACE",7]', b'["REPLACE",true]'),
            valid.replace(b'["REPLACE",7]', b'["REQUIRE_GTE",0]'),
            valid.replace(b'["REPLACE",7]', b'["REPLACE",9223372036854775808]'),
        ]
        with patch("holosim.h_stack.execute_inv_transition_with_receipt") as evaluate:
            for artifact in malformed:
                with self.subTest(artifact_length=len(artifact)):
                    with self.assertRaises(HStackError):
                        execute_program(artifact)
            evaluate.assert_not_called()

    def test_invalid_initial_state_rejects_without_result(self):
        source = "state -1\ninvariant state >= 0\ntransition 7\n"
        with self.assertRaises(InvariantViolation):
            execute_program(compile_source(source))
        with self.assertRaises(InvariantViolation):
            execute_sequence(source)

    def test_exact_integer_arithmetic_at_maximum_transition_count(self):
        source = (
            f"state {MAX_OPERAND}\ninvariant state >= {MIN_OPERAND}\n"
            + f"transition subtract {MIN_OPERAND}\n" * MAX_TRANSITIONS
        )
        result = execute_program(compile_source(source))
        self.assertEqual(result, execute_sequence(source))
        self.assertEqual(len(result.receipts), MAX_TRANSITIONS)
        self.assertEqual(result.final_state, MAX_OPERAND - MAX_TRANSITIONS * MIN_OPERAND)
        self.assertGreater(result.final_state, MAX_OPERAND)

    def test_rejection_preserves_boundary_and_order(self):
        source = f"state {MIN_OPERAND}\ninvariant state >= {MIN_OPERAND}\ntransition subtract 1\ntransition {MAX_OPERAND}\ntransition subtract -1\n"
        result = execute_program(compile_source(source))
        self.assertEqual(result, execute_sequence(source))
        self.assertEqual([r.accepted for r in result.receipts], [False, True, True])
        self.assertEqual(result.receipts[0].candidate_state, MIN_OPERAND - 1)
        self.assertEqual(result.receipts[0].resulting_state, MIN_OPERAND)
        self.assertEqual(result.final_state, MAX_OPERAND + 1)

    def test_cli_reports_existing_receipts_and_denies_authority(self):
        artifact = compile_source(SOURCE)
        command = [sys.executable, "-m", "holosim.h_stack", "execute"]
        first = subprocess.run(command, input=artifact, capture_output=True, check=True, timeout=15)
        second = subprocess.run(command, input=artifact, capture_output=True, check=True, timeout=15)
        self.assertEqual(first.stdout, second.stdout)
        report = json.loads(first.stdout)
        self.assertEqual(report, {
            "type": "h_stack_execution_observation",
            "version": 1,
            "artifact_sha256": hashlib.sha256(artifact).hexdigest(),
            "final_state": 7,
            "receipts": [receipt_to_data(r) for r in execute_sequence(SOURCE).receipts],
            "accepted": False,
            "truth_claimed": False,
            "write_authority": "NONE",
            "execution_authority": "NONE",
        })
        self.assertEqual(
            tuple(receipt_from_data(r) for r in report["receipts"]),
            execute_sequence(SOURCE).receipts,
        )

    def test_cli_failure_emits_no_result_bytes(self):
        command = [sys.executable, "-m", "holosim.h_stack", "execute"]
        invalid = compile_source("state -1\ninvariant state >= 0\ntransition 7\n")
        for artifact in (b"{}", invalid):
            with self.subTest(artifact=artifact):
                result = subprocess.run(command, input=artifact, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"H-Stack rejected input", result.stderr)


if __name__ == "__main__":
    unittest.main()
