# H-Stack — Hologram Stack (v1 experiment)

**PARTIAL / ACCEPTED: false.** H-Stack is an experimental bounded
compiler/decompiler representation for the existing INV source language.
It does not replace the INV parser, semantics, transition receipts, or
CPython-specific `verified_decompiler.py`. S-Stack and other stack identities
and integration remain outside this scope.

## Boundary

The compiler takes UTF-8 INV source, uses `inv_source.parse_sequence`, and
produces canonical ASCII JSON bytes. The decompiler takes those exact bytes,
validates their shape and order, and reconstructs canonical INV source.
Recompilation must reproduce the identical artifact. The format is an
ordered, linear instruction representation, not an operand-stack virtual
machine, native executable, or arbitrary Python decompiler.

For example:

```text
state 5
invariant state >= 0
transition subtract 2
transition subtract 10
transition 7
```

compiles to:

```json
{"format":"h-stack","instructions":[["STATE",5],["REQUIRE_GTE",0],["SUBTRACT",2],["SUBTRACT",10],["REPLACE",7]],"version":1}
```

The artifact includes one terminal LF. Keys are sorted, separators compact,
ASCII encoded, and no extra fields are accepted. Noncanonical JSON, including
duplicate keys, alternative numeric spellings and leading/trailing whitespace,
is rejected rather than silently repaired.

- Exactly one STATE, one REQUIRE_GTE, then one through 64 REPLACE/SUBTRACT instructions.
- Each operand is an exact integer in the signed 64-bit range. Booleans,
  floats, unknown operations, invalid instruction order and shapes are rejected.
- Input source and artifact each have a 16 KiB bound.
- Source follows the existing INV parser's lexical behavior within the new
  bounds. Whitespace, blank lines and alternate integer spellings may be lost.
- Canonical reconstructed source ends with LF. Original source byte identity
  is not claimed.
- These are operand bounds, not bounds on eventual runtime arithmetic.
  No instruction is evaluated by compilation or decompilation. An invalid
  initial state may compile; existing INV execution determines whether it is
  admissible. No host-language code evaluation, loops, external effects,
  runtime promotion, automatic persistence or authority is introduced.

## API

```python
from holosim.h_stack import compile_source, decompile_program
from holosim.inv_source import execute_sequence

source = "state 5\ninvariant state >= 0\ntransition subtract 2\ntransition subtract 10\ntransition 7\n"
artifact = compile_source(source)
reconstructed = decompile_program(artifact)
assert compile_source(reconstructed) == artifact
# Separate, explicit evaluation through the existing runtime:
assert execute_sequence(source) == execute_sequence(reconstructed)
```

The last comparison is a bounded observation for that supplied program, not
proof of arbitrary semantic equivalence. Its transition decisions preserve
the valid state on rejection (3, 3, 7). It does not grant permission to
perform external effects.

## Command line

The explicit codec reads bounded stdin and writes result bytes to stdout:
`python -m holosim.h_stack compile` or
`python -m holosim.h_stack decompile`. Invalid input exits 1 and writes no
result bytes. No files are created by the codec. For byte-exact output on
Windows, use the Python API with explicitly chosen file paths if persistence
is desired; text pipelines may change encoding or line endings.

## Verification

Tests check known exact artifact bytes, canonical source reconstruction,
parser semantics, existing runtime receipt equality and rejection,
non-execution, bounds, malformed instructions and fresh-process CLI behavior.
No claim of complete language coverage, native code generation, arbitrary
artifact identification, authentication or execution authority is made.

`accepted: false`; `write_authority: NONE`; `execution_authority: NONE`.
