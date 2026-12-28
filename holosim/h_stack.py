"""H-Stack v1: bounded, reversible representation of existing INV source.

Compilation and reconstruction are structural operations, not execution,
authorization, proof of successful execution or exact source recovery.
Explicit execution evaluates validated instructions through INV semantics.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys

from holosim.inv_receipt_serialization import receipt_to_data
from holosim.inv_runtime import (
    GreaterThanOrEqualInvariant,
    InvariantViolation,
    ReplaceTransition,
    SubtractTransition,
    execute_inv_transition_with_receipt,
)
from holosim.inv_source import INVSequenceResult, INVSourceError, parse_sequence

FORMAT = "h-stack"
VERSION = 1
MAX_SOURCE_BYTES = 16 * 1024
MAX_ARTIFACT_BYTES = 16 * 1024
MAX_TRANSITIONS = 64
MIN_OPERAND = -(2**63)
MAX_OPERAND = 2**63 - 1

# Binary v1 is a distinct encoding of the same canonical instruction sequence.
BINARY_MAGIC = b"HSTK"
BINARY_VERSION = 1
_BINARY_HEADER = struct.Struct(">4sBB")
_BINARY_INSTRUCTION = struct.Struct(">Bq")
_BINARY_OPCODES = ("STATE", "REQUIRE_GTE", "REPLACE", "SUBTRACT")
MAX_BINARY_BYTES = _BINARY_HEADER.size + (MAX_TRANSITIONS + 2) * _BINARY_INSTRUCTION.size


class HStackError(ValueError):
    """Input lies outside the H-Stack v1 representation boundary."""


def _operand(value: object) -> int:
    if type(value) is not int or not MIN_OPERAND <= value <= MAX_OPERAND:
        raise HStackError("operand must be a signed 64-bit integer")
    return value


def _encode(instructions: list[list[str | int]]) -> bytes:
    record = {"format": FORMAT, "version": VERSION, "instructions": instructions}
    return (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def compile_source(source: str) -> bytes:
    """Compile existing INV syntax to canonical, versioned instruction bytes."""
    if type(source) is not str or len(source) > MAX_SOURCE_BYTES:
        raise HStackError("source outside text bounds")
    try:
        raw = source.encode("utf-8")
    except UnicodeError as exc:
        raise HStackError("invalid source encoding") from exc
    if not raw or len(raw) > MAX_SOURCE_BYTES:
        raise HStackError("source outside byte bounds")
    try:
        program = parse_sequence(source)
    except INVSourceError as exc:
        raise HStackError("unsupported INV source") from exc
    if not 1 <= len(program.transitions) <= MAX_TRANSITIONS:
        raise HStackError("transition count outside bounds")
    instructions = [
        ["STATE", _operand(program.state)],
        ["REQUIRE_GTE", _operand(program.invariant.minimum)],
    ]
    for transition in program.transitions:
        if type(transition) is ReplaceTransition:
            instructions.append(["REPLACE", _operand(transition.value)])
        elif type(transition) is SubtractTransition:
            instructions.append(["SUBTRACT", _operand(transition.amount)])
        else:
            raise HStackError("unsupported transition semantic")
    return _encode(instructions)


def _validate_instructions(instructions: object) -> tuple[tuple[str, int], ...]:
    """Shared instruction schema, operand bounds and order for both formats."""
    if type(instructions) is not list or not 3 <= len(instructions) <= MAX_TRANSITIONS + 2:
        raise HStackError("instruction count outside bounds")
    decoded: list[tuple[str, int]] = []
    for index, instruction in enumerate(instructions):
        if type(instruction) is not list or len(instruction) != 2:
            raise HStackError("invalid instruction shape")
        opcode, operand = instruction
        if type(opcode) is not str:
            raise HStackError("invalid opcode")
        operand = _operand(operand)
        allowed = ("STATE",) if index == 0 else (
            ("REQUIRE_GTE",) if index == 1 else ("REPLACE", "SUBTRACT")
        )
        if opcode not in allowed:
            raise HStackError("unsupported opcode or instruction order")
        decoded.append((opcode, operand))
    return tuple(decoded)


def _decode_instructions(artifact: bytes) -> tuple[tuple[str, int], ...]:
    """Validate the entire canonical artifact before exposing instructions."""
    if type(artifact) is not bytes or not 1 <= len(artifact) <= MAX_ARTIFACT_BYTES:
        raise HStackError("artifact outside byte bounds")
    try:
        record = json.loads(artifact.decode("ascii"))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise HStackError("invalid artifact encoding") from exc
    if (
        type(record) is not dict
        or set(record) != {"format", "version", "instructions"}
        or record["format"] != FORMAT
        or type(record["version"]) is not int
        or record["version"] != VERSION
    ):
        raise HStackError("unsupported artifact format")
    instructions = record["instructions"]
    decoded = _validate_instructions(instructions)
    # Require exact canonical bytes, including key order and the final newline.
    # This also rejects duplicate fields, alternate numeric encodings and
    # trailing content that a permissive JSON decoder could otherwise accept.
    if _encode(instructions) != artifact:
        raise HStackError("noncanonical artifact")
    return decoded


def pack_program(artifact: bytes) -> bytes:
    """Encode a complete canonical JSON artifact as binary v1; do not execute."""
    instructions = _decode_instructions(artifact)
    return _BINARY_HEADER.pack(BINARY_MAGIC, BINARY_VERSION, len(instructions)) + b"".join(
        _BINARY_INSTRUCTION.pack(_BINARY_OPCODES.index(opcode), operand)
        for opcode, operand in instructions
    )


def _decode_binary_instructions(binary: bytes) -> tuple[tuple[str, int], ...]:
    """Validate the entire binary artifact without reconstructing JSON."""
    if type(binary) is not bytes or not _BINARY_HEADER.size <= len(binary) <= MAX_BINARY_BYTES:
        raise HStackError("binary artifact outside byte bounds")
    magic, version, count = _BINARY_HEADER.unpack_from(binary)
    if magic != BINARY_MAGIC or version != BINARY_VERSION:
        raise HStackError("unsupported binary format")
    if not 3 <= count <= MAX_TRANSITIONS + 2:
        raise HStackError("binary instruction count outside bounds")
    if len(binary) != _BINARY_HEADER.size + count * _BINARY_INSTRUCTION.size:
        raise HStackError("binary artifact length mismatch")
    instructions = []
    for code, operand in _BINARY_INSTRUCTION.iter_unpack(binary[_BINARY_HEADER.size:]):
        if code >= len(_BINARY_OPCODES):
            raise HStackError("unsupported binary opcode")
        instructions.append([_BINARY_OPCODES[code], operand])
    # Fixed-width records and exact length give one representation per sequence.
    return _validate_instructions(instructions)


def unpack_program(binary: bytes) -> bytes:
    """Validate binary v1 and reconstruct exact canonical JSON, without execution."""
    instructions = _decode_binary_instructions(binary)
    return _encode([[opcode, operand] for opcode, operand in instructions])


def decompile_program(artifact: bytes) -> str:
    """Reconstruct canonical INV source without evaluating any instruction."""
    instructions = _decode_instructions(artifact)
    lines = [
        f"state {instructions[0][1]}",
        f"invariant state >= {instructions[1][1]}",
    ]
    for opcode, operand in instructions[2:]:
        if opcode == "REPLACE":
            lines.append(f"transition {operand}")
        else:
            lines.append(f"transition subtract {operand}")
    source = "\n".join(lines) + "\n"
    if compile_source(source) != artifact:
        raise HStackError("reconstruction round-trip mismatch")
    return source


def execute_program(artifact: bytes) -> INVSequenceResult:
    """Explicitly evaluate the complete validated artifact with INV receipts.

    No source reconstruction, host-language evaluation, external effects,
    or authority is involved. Initial invariant violations retain the
    existing runtime exception. Arithmetic retains INV's integer semantics.
    """
    return _execute_instructions(_decode_instructions(artifact))


def execute_binary_program(binary: bytes) -> INVSequenceResult:
    """Evaluate complete validated binary instructions without source or JSON reconstruction."""
    return _execute_instructions(_decode_binary_instructions(binary))


def _execute_instructions(instructions: tuple[tuple[str, int], ...]) -> INVSequenceResult:
    """Single INV evaluation path; callers must first validate the entire artifact."""
    state = instructions[0][1]
    invariant = GreaterThanOrEqualInvariant(minimum=instructions[1][1])
    receipts = []
    for opcode, operand in instructions[2:]:
        operation = (
            ReplaceTransition(value=operand) if opcode == "REPLACE"
            else SubtractTransition(amount=operand)
        )
        receipt = execute_inv_transition_with_receipt(state, operation, invariant)
        receipts.append(receipt)
        state = receipt.resulting_state
    return INVSequenceResult(final_state=state, receipts=tuple(receipts))


def _execution_output(artifact: bytes, *, binary: bool = False) -> bytes:
    """Report the in-memory evaluation, not an authenticated execution receipt."""
    result = execute_binary_program(artifact) if binary else execute_program(artifact)
    report = {
        "type": "h_stack_binary_execution_observation" if binary else "h_stack_execution_observation",
        "version": 1,
        "artifact_sha256": hashlib.sha256(artifact).hexdigest(),
        "final_state": result.final_state,
        "receipts": [receipt_to_data(receipt) for receipt in result.receipts],
        "accepted": False,
        "truth_claimed": False,
        "write_authority": "NONE",
        "execution_authority": "NONE",
    }
    return (json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def main(argv: list[str] | None = None) -> int:
    """Explicit stdin/stdout operations; no file writes or implicit execution."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("compile", "decompile", "execute", "pack", "unpack", "execute-binary"))
    args = parser.parse_args(argv)
    try:
        if args.operation == "compile":
            raw = sys.stdin.buffer.read(MAX_SOURCE_BYTES + 1)
            if len(raw) > MAX_SOURCE_BYTES:
                raise HStackError("source outside byte bounds")
            result = compile_source(raw.decode("utf-8"))
        elif args.operation in ("unpack", "execute-binary"):
            raw = sys.stdin.buffer.read(MAX_BINARY_BYTES + 1)
            if args.operation == "unpack":
                result = unpack_program(raw)
            else:
                result = _execution_output(raw, binary=True)
        else:
            raw = sys.stdin.buffer.read(MAX_ARTIFACT_BYTES + 1)
            if args.operation == "decompile":
                result = decompile_program(raw).encode("ascii")
            elif args.operation == "pack":
                result = pack_program(raw)
            else:
                result = _execution_output(raw)
    except UnicodeError:
        print("H-Stack rejected input: invalid UTF-8 source", file=sys.stderr)
        return 1
    except (HStackError, InvariantViolation) as exc:
        print(f"H-Stack rejected input: {exc}", file=sys.stderr)
        return 1
    sys.stdout.buffer.write(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
