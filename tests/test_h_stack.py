import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from holosim.h_stack import (
    HStackError,
    MAX_ARTIFACT_BYTES,
    MAX_OPERAND,
    MAX_SOURCE_BYTES,
    MAX_TRANSITIONS,
    MIN_OPERAND,
    compile_source,
    decompile_program,
)
from holosim.inv_source import execute_sequence, parse_sequence

SOURCE = "state 5\ninvariant state >= 0\ntransition subtract 2\ntransition subtract 10\ntransition 7\n"
EXPECTED = b'{"format":"h-stack","instructions":[["STATE",5],["REQUIRE_GTE",0],["SUBTRACT",2],["SUBTRACT",10],["REPLACE",7]],"version":1}\n'


def canonical(record):
    return (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


class HStackTests(unittest.TestCase):
    def test_exact_versioned_instruction_bytes(self):
        self.assertEqual(compile_source(SOURCE), EXPECTED)
        self.assertEqual(decompile_program(EXPECTED), SOURCE)
        self.assertEqual(compile_source(decompile_program(EXPECTED)), EXPECTED)

    def test_normalization_preserves_parser_semantics_not_original_bytes(self):
        variant = "\n  state   +05\r\n invariant state >= +0\r\n transition subtract 02\ntransition subtract 10\ntransition +7\n"
        artifact = compile_source(variant)
        restored = decompile_program(artifact)
        self.assertEqual(artifact, EXPECTED)
        self.assertNotEqual(restored, variant)
        self.assertEqual(parse_sequence(restored), parse_sequence(variant))

    def test_existing_runtime_decisions_and_receipts_match(self):
        restored = decompile_program(compile_source(SOURCE))
        original = execute_sequence(SOURCE)
        self.assertEqual(execute_sequence(restored), original)
        self.assertEqual([r.accepted for r in original.receipts], [True, False, True])
        self.assertEqual([r.resulting_state for r in original.receipts], [3, 3, 7])

    def test_codec_does_not_execute_or_admit_initial_state(self):
        source = "state -1\ninvariant state >= 0\ntransition 2\n"
        with patch("holosim.inv_source.execute_inv_transition_with_receipt", side_effect=AssertionError("execution forbidden")), patch("holosim.inv_source.execute_inv_transition", side_effect=AssertionError("execution forbidden")):
            self.assertEqual(decompile_program(compile_source(source)), source)

    def test_source_and_operand_bounds(self):
        for value in (MIN_OPERAND, MAX_OPERAND, -1, 0):
            source = f"state {value}\ninvariant state >= {value}\ntransition {value}\n"
            self.assertEqual(decompile_program(compile_source(source)), source)
        base = "state 5\ninvariant state >= 0\n"
        self.assertEqual(decompile_program(compile_source(base + "transition 2\n" * MAX_TRANSITIONS)), base + "transition 2\n" * MAX_TRANSITIONS)
        bad = [
            b"not text", "", " " * (MAX_SOURCE_BYTES + 1), "\ud800",
            "é" * MAX_SOURCE_BYTES, base + "transition 2\n" * (MAX_TRANSITIONS + 1),
            base + f"transition {MAX_OPERAND + 1}", base + f"transition subtract {MIN_OPERAND - 1}",
            f"state {MAX_OPERAND + 1}\ninvariant state >= 0\ntransition 1",
            f"state 1\ninvariant state >= {MIN_OPERAND - 1}\ntransition 2",
            base + "transition import os", "state 5\ninvariant state < 0\ntransition 1",
        ]
        for source in bad:
            with self.subTest(source_type=type(source).__name__):
                with self.assertRaises(HStackError):
                    compile_source(source)

    def test_rejects_noncanonical_or_malformed_bytes(self):
        bad = [
            None, bytearray(EXPECTED), b"", b" " * (MAX_ARTIFACT_BYTES + 1),
            b"\xff", b"{", b"[" * 3000 + b"]" * 3000,
            EXPECTED.rstrip(), EXPECTED + b"\n", EXPECTED.replace(b'":', b'": ', 1),
            EXPECTED.replace(b'"version":1', b'"version":1,"version":1'),
            EXPECTED.replace(b'["STATE",5]', b'["STATE",-0]'),
            EXPECTED.replace(b'["STATE",5]', b'["STATE",5.0]'),
        ]
        for data in bad:
            with self.subTest(data_type=type(data).__name__):
                with self.assertRaises(HStackError):
                    decompile_program(data)

    def test_rejects_unknown_schema_and_instruction_shapes(self):
        changes = [
            {"format": "unknown"}, {"version": True}, {"version": 2}, {"extra": False},
            {"instructions": []},
            {"instructions": [["STATE", 0], ["REQUIRE_GTE", 0]]},
            {"instructions": [["REQUIRE_GTE", 0], ["STATE", 0], ["REPLACE", 1]]},
            {"instructions": [["STATE", 0], ["REQUIRE_GTE", 0], ["CALL", 1]]},
            {"instructions": [["STATE", True], ["REQUIRE_GTE", 0], ["REPLACE", 1]]},
            {"instructions": [["STATE", 0], ["REQUIRE_GTE", 0], ["REPLACE", MAX_OPERAND + 1]]},
            {"instructions": [["STATE", 0], ["REQUIRE_GTE", 0], ["SUBTRACT", 2, 3]]},
            {"instructions": [["STATE", 0], ["REQUIRE_GTE", 0], [["REPLACE"], 2]]},
            {"instructions": [["STATE", 0], ["REQUIRE_GTE", 0], ["STATE", 2]]},
            {"instructions": [["STATE", 0], ["REQUIRE_GTE", 0]] + [["REPLACE", 1]] * (MAX_TRANSITIONS + 1)},
        ]
        for update in changes:
            with self.subTest(update=update):
                record = json.loads(EXPECTED)
                record.update(update)
                with self.assertRaises(HStackError):
                    decompile_program(canonical(record))

    def test_cli_round_trip_and_fail_closed_output(self):
        command = [sys.executable, "-m", "holosim.h_stack"]
        compiled = subprocess.run(command + ["compile"], input=SOURCE.encode("utf-8"), capture_output=True, check=True, timeout=15)
        self.assertEqual(compiled.stdout, EXPECTED)
        restored = subprocess.run(command + ["decompile"], input=compiled.stdout, capture_output=True, check=True, timeout=15)
        self.assertEqual(restored.stdout, SOURCE.encode("ascii"))
        rejected = subprocess.run(command + ["decompile"], input=b"{}", capture_output=True, timeout=15)
        self.assertEqual(rejected.returncode, 1)
        self.assertEqual(rejected.stdout, b"")
        self.assertIn(b"rejected input", rejected.stderr)


if __name__ == "__main__":
    unittest.main()
