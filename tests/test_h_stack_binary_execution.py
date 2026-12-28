"""Explicit binary execution through existing INV decisions and receipts."""

import hashlib
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from holosim.h_stack import (
    HStackError,
    MAX_BINARY_BYTES,
    MAX_OPERAND,
    MAX_TRANSITIONS,
    MIN_OPERAND,
    compile_source,
    execute_binary_program,
    execute_program,
    pack_program,
)
from holosim.inv_receipt_serialization import receipt_from_data, receipt_to_data
from holosim.inv_runtime import InvariantViolation, verify_transition_receipt
from holosim.inv_source import execute_sequence

SOURCE = "state 5\ninvariant state >= 0\ntransition subtract 2\ntransition subtract 10\ntransition 7\n"
BINARY = bytes.fromhex(
    "4853544b0105"
    "000000000000000005"
    "010000000000000000"
    "030000000000000002"
    "03000000000000000a"
    "020000000000000007"
)


class HStackBinaryExecutionTests(unittest.TestCase):
    def test_direct_binary_matches_source_and_json_receipts(self):
        artifact = compile_source(SOURCE)
        self.assertEqual(pack_program(artifact), BINARY)
        result = execute_binary_program(BINARY)
        self.assertEqual(result, execute_sequence(SOURCE))
        self.assertEqual(result, execute_program(artifact))
        self.assertEqual(result.final_state, 7)
        self.assertEqual([r.accepted for r in result.receipts], [True, False, True])
        self.assertEqual([r.resulting_state for r in result.receipts], [3, 3, 7])
        self.assertTrue(all(verify_transition_receipt(r) for r in result.receipts))

    def test_direct_evaluation_does_not_reconstruct_json_or_source(self):
        expected = execute_sequence(SOURCE)
        with (
            patch("holosim.h_stack._encode", side_effect=AssertionError("JSON encode forbidden")),
            patch("holosim.h_stack.json.loads", side_effect=AssertionError("JSON parse forbidden")),
            patch("holosim.h_stack.json.dumps", side_effect=AssertionError("JSON serialize forbidden")),
            patch("holosim.h_stack._decode_instructions", side_effect=AssertionError("JSON decode forbidden")),
            patch("holosim.h_stack.unpack_program", side_effect=AssertionError("unpack forbidden")),
            patch("holosim.h_stack.execute_program", side_effect=AssertionError("JSON execution forbidden")),
            patch("holosim.h_stack.compile_source", side_effect=AssertionError("compile forbidden")),
            patch("holosim.h_stack.decompile_program", side_effect=AssertionError("decompile forbidden")),
            patch("holosim.h_stack.parse_sequence", side_effect=AssertionError("parse forbidden")),
        ):
            self.assertEqual(execute_binary_program(BINARY), expected)

    def test_malformed_artifact_rejected_before_any_transition(self):
        for invalid in (
            None, bytearray(BINARY), b"", b"x" * (MAX_BINARY_BYTES + 1),
            compile_source(SOURCE), b"FAIL" + BINARY[4:],
            BINARY[:4] + b"\x02" + BINARY[5:],
            BINARY[:5] + b"\x02" + BINARY[6:],
            BINARY[:5] + b"\x43" + BINARY[6:],
            BINARY[:5] + b"\x04" + BINARY[6:],
            BINARY[:-1], BINARY + b"\x00",
            BINARY[:6] + b"\x01" + BINARY[7:],
            BINARY[:42] + b"\x00" + BINARY[43:],
            BINARY[:42] + b"\xff" + BINARY[43:],
        ):
            with self.subTest(data_type=type(invalid).__name__):
                with patch("holosim.h_stack.execute_inv_transition_with_receipt") as evaluate:
                    with self.assertRaises(HStackError):
                        execute_binary_program(invalid)
                    evaluate.assert_not_called()

    def test_invalid_initial_state_raises_existing_exception(self):
        artifact = pack_program(compile_source("state -1\ninvariant state >= 0\ntransition 7\n"))
        with self.assertRaises(InvariantViolation):
            execute_binary_program(artifact)

    def test_exact_arithmetic_at_maximum_count(self):
        source = (
            f"state {MAX_OPERAND}\ninvariant state >= {MIN_OPERAND}\n"
            + f"transition subtract {MIN_OPERAND}\n" * MAX_TRANSITIONS
        )
        binary = pack_program(compile_source(source))
        self.assertEqual(len(binary), MAX_BINARY_BYTES)
        result = execute_binary_program(binary)
        self.assertEqual(result, execute_sequence(source))
        self.assertEqual(len(result.receipts), MAX_TRANSITIONS)
        self.assertEqual(result.final_state, MAX_OPERAND - MAX_TRANSITIONS * MIN_OPERAND)
        self.assertGreater(result.final_state, MAX_OPERAND)

    def test_rejection_preserves_previous_state_and_order(self):
        source = f"state {MIN_OPERAND}\ninvariant state >= {MIN_OPERAND}\ntransition subtract 1\ntransition {MAX_OPERAND}\ntransition subtract -1\n"
        result = execute_binary_program(pack_program(compile_source(source)))
        self.assertEqual(result, execute_sequence(source))
        self.assertEqual([r.accepted for r in result.receipts], [False, True, True])
        self.assertEqual(result.receipts[0].candidate_state, MIN_OPERAND - 1)
        self.assertEqual(result.receipts[0].resulting_state, MIN_OPERAND)
        self.assertEqual(result.final_state, MAX_OPERAND + 1)

    def test_cli_observation_binds_binary_not_json_and_denies_authority(self):
        cmd = [sys.executable, "-m", "holosim.h_stack"]
        def run(operation, data):
            return subprocess.run(cmd + [operation], input=data, capture_output=True, check=True, timeout=15).stdout

        first = run("execute-binary", BINARY)
        self.assertEqual(first, run("execute-binary", BINARY))
        report = json.loads(first)
        expected = execute_sequence(SOURCE)
        self.assertEqual(report, {
            "type": "h_stack_binary_execution_observation",
            "version": 1,
            "artifact_sha256": hashlib.sha256(BINARY).hexdigest(),
            "final_state": expected.final_state,
            "receipts": [receipt_to_data(r) for r in expected.receipts],
            "accepted": False,
            "truth_claimed": False,
            "write_authority": "NONE",
            "execution_authority": "NONE",
        })
        self.assertEqual(tuple(receipt_from_data(r) for r in report["receipts"]), expected.receipts)
        artifact = compile_source(SOURCE)
        json_report = json.loads(run("execute", artifact))
        self.assertNotEqual(json_report["artifact_sha256"], report["artifact_sha256"])
        self.assertEqual(json_report["artifact_sha256"], hashlib.sha256(artifact).hexdigest())
        self.assertEqual(json_report, {**report, "type": "h_stack_execution_observation",
                                      "artifact_sha256": hashlib.sha256(artifact).hexdigest()})
        # A different valid binary is not an authenticated copy of the original.
        changed = BINARY[:-1] + b"\x08"
        changed_report = json.loads(run("execute-binary", changed))
        self.assertEqual(changed_report["artifact_sha256"], hashlib.sha256(changed).hexdigest())
        self.assertEqual(changed_report["final_state"], 8)

    def test_cli_fail_closed_and_explicit_format_boundary(self):
        command = [sys.executable, "-m", "holosim.h_stack"]
        invalid_initial = pack_program(compile_source("state -1\ninvariant state >= 0\ntransition 7\n"))
        for operation, data in (
            ("execute-binary", b""), ("execute-binary", compile_source(SOURCE)),
            ("execute-binary", BINARY[:-1]), ("execute-binary", BINARY + b"\x00"),
            ("execute-binary", b"x" * (MAX_BINARY_BYTES + 1)),
            ("execute-binary", invalid_initial), ("execute", BINARY),
        ):
            with self.subTest(operation=operation):
                result = subprocess.run(command + [operation], input=data, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"H-Stack rejected input", result.stderr)


if __name__ == "__main__":
    unittest.main()
