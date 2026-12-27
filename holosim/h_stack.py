"""H-Stack v1: bounded, reversible representation of existing INV source.

Compilation and reconstruction are structural operations, not execution,
authorization, proof of successful execution or exact source recovery.
"""

from __future__ import annotations

import argparse
import json
import sys

from holosim.inv_runtime import ReplaceTransition, SubtractTransition
from holosim.inv_source import INVSourceError, parse_sequence

FORMAT = "h-stack"
VERSION = 1
MAX_SOURCE_BYTES = 16 * 1024
MAX_ARTIFACT_BYTES = 16 * 1024
MAX_TRANSITIONS = 64
MIN_OPERAND = -(2**63)
MAX_OPERAND = 2**63 - 1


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


def decompile_program(artifact: bytes) -> str:
    """Reconstruct canonical INV source without evaluating any instruction."""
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
    if type(instructions) is not list or not 3 <= len(instructions) <= MAX_TRANSITIONS + 2:
        raise HStackError("instruction count outside bounds")
    lines: list[str] = []
    for index, instruction in enumerate(instructions):
        if type(instruction) is not list or len(instruction) != 2:
            raise HStackError("invalid instruction shape")
        opcode, operand = instruction
        if type(opcode) is not str:
            raise HStackError("invalid opcode")
        operand = _operand(operand)
        if index == 0 and opcode == "STATE":
            lines.append(f"state {operand}")
        elif index == 1 and opcode == "REQUIRE_GTE":
            lines.append(f"invariant state >= {operand}")
        elif index >= 2 and opcode == "REPLACE":
            lines.append(f"transition {operand}")
        elif index >= 2 and opcode == "SUBTRACT":
            lines.append(f"transition subtract {operand}")
        else:
            raise HStackError("unsupported opcode or instruction order")
    # Require exact canonical bytes, including key order and the final newline.
    # This also rejects duplicate fields, alternate numeric encodings and
    # trailing content that a permissive JSON decoder could otherwise accept.
    if _encode(instructions) != artifact:
        raise HStackError("noncanonical artifact")
    source = "\n".join(lines) + "\n"
    if compile_source(source) != artifact:
        raise HStackError("reconstruction round-trip mismatch")
    return source


def main(argv: list[str] | None = None) -> int:
    """Explicit stdin/stdout codec; no execution or file writes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("compile", "decompile"))
    args = parser.parse_args(argv)
    try:
        if args.operation == "compile":
            raw = sys.stdin.buffer.read(MAX_SOURCE_BYTES + 1)
            if len(raw) > MAX_SOURCE_BYTES:
                raise HStackError("source outside byte bounds")
            result = compile_source(raw.decode("utf-8"))
        else:
            raw = sys.stdin.buffer.read(MAX_ARTIFACT_BYTES + 1)
            result = decompile_program(raw).encode("ascii")
    except UnicodeError:
        print("H-Stack rejected input: invalid UTF-8 source", file=sys.stderr)
        return 1
    except HStackError as exc:
        print(f"H-Stack rejected input: {exc}", file=sys.stderr)
        return 1
    sys.stdout.buffer.write(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
