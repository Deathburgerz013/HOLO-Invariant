"""Binary encoding of canonical H-Stack v1 artifacts, without execution."""

import subprocess
import sys
import unittest
from unittest.mock import patch

from holosim.h_stack import (
    HStackError,
    MAX_ARTIFACT_BYTES,
    MAX_BINARY_BYTES,
    MAX_OPERAND,
    MAX_TRANSITIONS,
    MIN_OPERAND,
    compile_source,
    decompile_program,
    execute_program,
    pack_program,
    unpack_program,
)
from holosim.inv_runtime import InvariantViolation
from holosim.inv_source import execute_sequence

SOURCE = "state 5\ninvariant state >= 0\ntransition subtract 2\ntransition subtract 10\ntransition 7\n"
JSON = b'{"format":"h-stack","instructions":[["STATE",5],["REQUIRE_GTE",0],["SUBTRACT",2],["SUBTRACT",10],["REPLACE",7]],"version":1}\n'
BINARY = bytes.fromhex(
    "4853544b0105"            # HSTK, version 1, five instructions
    "000000000000000005"      # STATE 5
    "010000000000000000"      # REQUIRE_GTE 0
    "030000000000000002"      # SUBTRACT 2
    "03000000000000000a"      # SUBTRACT 10
    "020000000000000007"      # REPLACE 7
)


class HStackBinaryTests(unittest.TestCase):
    def test_known_exact_bytes_and_both_round_trips(self):
        self.assertEqual(compile_source(SOURCE), JSON)
        self.assertEqual(pack_program(JSON), BINARY)
        self.assertEqual(unpack_program(BINARY), JSON)
        self.assertEqual(pack_program(unpack_program(BINARY)), BINARY)
        self.assertEqual(unpack_program(pack_program(JSON)), JSON)
        self.assertEqual(decompile_program(unpack_program(BINARY)), SOURCE)
        self.assertEqual(len(BINARY), 51)

    def test_signed_operands_and_count_bounds(self):
        source = (
            f"state {MIN_OPERAND}\ninvariant state >= {MAX_OPERAND}\n"
            f"transition subtract -1\ntransition {MAX_OPERAND}\n"
        )
        artifact = compile_source(source)
        binary = pack_program(artifact)
        self.assertEqual(binary, bytes.fromhex(
            "4853544b0104"
            "008000000000000000"
            "017fffffffffffffff"
            "03ffffffffffffffff"
            "027fffffffffffffff"
        ))
        self.assertEqual(unpack_program(binary), artifact)
        for count, size in ((1, 33), (MAX_TRANSITIONS, 600)):
            with self.subTest(count=count):
                artifact = compile_source("state 0\ninvariant state >= 0\n" + "transition 0\n" * count)
                binary = pack_program(artifact)
                self.assertEqual(len(binary), size)
                self.assertEqual(binary[5], count + 2)
                self.assertEqual(unpack_program(binary), artifact)
                self.assertEqual(pack_program(unpack_program(binary)), binary)
        self.assertEqual(MAX_BINARY_BYTES, 600)

    def test_conversions_neither_parse_source_nor_evaluate(self):
        artifact = compile_source("state -1\ninvariant state >= 0\ntransition 7\n")
        with (
            patch("holosim.h_stack.parse_sequence", side_effect=AssertionError("parse forbidden")),
            patch("holosim.h_stack.compile_source", side_effect=AssertionError("compile forbidden")),
            patch("holosim.h_stack.decompile_program", side_effect=AssertionError("decompile forbidden")),
            patch("holosim.h_stack.execute_program", side_effect=AssertionError("execute forbidden")),
            patch("holosim.h_stack.execute_inv_transition_with_receipt", side_effect=AssertionError("transition forbidden")),
        ):
            self.assertEqual(unpack_program(pack_program(artifact)), artifact)
        with self.assertRaises(InvariantViolation):
            execute_program(unpack_program(pack_program(artifact)))

    def test_explicit_evaluation_after_unpack_preserves_receipts(self):
        original = execute_sequence(SOURCE)
        self.assertEqual(execute_program(unpack_program(BINARY)), original)
        self.assertEqual([r.accepted for r in original.receipts], [True, False, True])
        self.assertEqual([r.resulting_state for r in original.receipts], [3, 3, 7])
        source = (
            f"state {MAX_OPERAND}\ninvariant state >= {MIN_OPERAND}\n"
            + f"transition subtract {MIN_OPERAND}\n" * MAX_TRANSITIONS
        )
        result = execute_program(unpack_program(pack_program(compile_source(source))))
        self.assertEqual(result, execute_sequence(source))
        self.assertGreater(result.final_state, MAX_OPERAND)

    def test_pack_rejects_noncanonical_and_invalid_json(self):
        for data in (
            None, bytearray(JSON), b"", b"x" * (MAX_ARTIFACT_BYTES + 1), BINARY,
            JSON.rstrip(), JSON + b"\n", JSON.replace(b'":', b'": ', 1),
            JSON.replace(b'"version":1', b'"version":true'),
            JSON.replace(b'"version":1', b'"version":1,"version":1'),
            JSON.replace(b'["STATE",5]', b'["STATE",5.0]'),
            JSON.replace(b'["REPLACE",7]', b'["CALL",7]'),
            JSON.replace(b'["REPLACE",7]', b'["REPLACE",9223372036854775808]'),
        ):
            with self.subTest(data_type=type(data).__name__):
                with self.assertRaises(HStackError):
                    pack_program(data)

    def test_unpack_rejects_wrong_header_length_and_trailing_bytes(self):
        for data in (
            None, bytearray(BINARY), b"", b"x" * (MAX_BINARY_BYTES + 1), JSON,
            b"FAIL" + BINARY[4:], BINARY[:4] + b"\x02" + BINARY[5:],
            BINARY[:5] + b"\x00" + BINARY[6:],
            BINARY[:5] + b"\x02" + BINARY[6:],
            BINARY[:5] + b"\x43" + BINARY[6:],
            BINARY[:5] + b"\x04" + BINARY[6:],
            BINARY + b"\x00", BINARY + BINARY[6:15],
            *(BINARY[:i] for i in range(len(BINARY))),
        ):
            with self.subTest(data_length=len(data) if isinstance(data, bytes) else None):
                with self.assertRaises(HStackError):
                    unpack_program(data)

    def test_unpack_rejects_unknown_opcodes_and_order(self):
        for index, opcode in ((0, 1), (1, 0), (2, 0), (4, 1), (4, 4), (4, 255)):
            with self.subTest(index=index, opcode=opcode):
                offset = 6 + 9 * index
                invalid = BINARY[:offset] + bytes([opcode]) + BINARY[offset + 1:]
                with self.assertRaises(HStackError):
                    unpack_program(invalid)

    def test_cli_byte_exact_round_trip_and_explicit_format_boundary(self):
        command = [sys.executable, "-m", "holosim.h_stack"]
        def run(operation, data):
            return subprocess.run(command + [operation], input=data, capture_output=True, timeout=15)

        packed = run("pack", JSON)
        self.assertEqual((packed.returncode, packed.stdout), (0, BINARY))
        unpacked = run("unpack", packed.stdout)
        self.assertEqual((unpacked.returncode, unpacked.stdout), (0, JSON))
        for operation, data in (
            ("pack", JSON.rstrip()), ("pack", BINARY),
            ("unpack", JSON), ("unpack", BINARY[:-1]),
            ("unpack", b"x" * (MAX_BINARY_BYTES + 1)),
            ("decompile", BINARY), ("execute", BINARY),
        ):
            with self.subTest(operation=operation):
                rejected = run(operation, data)
                self.assertEqual(rejected.returncode, 1)
                self.assertEqual(rejected.stdout, b"")
                self.assertIn(b"H-Stack rejected input", rejected.stderr)


if __name__ == "__main__":
    unittest.main()
