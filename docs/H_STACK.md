# H-Stack — Hologram Stack (v1 experiment)

**PARTIAL / ACCEPTED: false.** H-Stack is an experimental bounded
compiler/decompiler and direct evaluation representation for existing INV source,
with an explicit binary codec and direct binary evaluation.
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
- Input source and JSON artifact each have a 16 KiB bound; binary artifacts
  have a separate 600-byte bound.
- Source follows the existing INV parser's lexical behavior within the new
  bounds. Whitespace, blank lines and alternate integer spellings may be lost.
- Canonical reconstructed source ends with LF. Original source byte identity
  is not claimed.
- These are operand bounds, not bounds on eventual runtime arithmetic.
  No instruction is evaluated by compilation or decompilation. An invalid
  initial state may compile; existing INV execution determines whether it is
  admissible. No host-language code evaluation, instruction-level loops,
  external effects, runtime promotion, automatic persistence or authority
  is introduced.

## API

```python
from holosim.h_stack import compile_source, decompile_program, execute_program
from holosim.inv_source import execute_sequence

source = "state 5\ninvariant state >= 0\ntransition subtract 2\ntransition subtract 10\ntransition 7\n"
artifact = compile_source(source)
reconstructed = decompile_program(artifact)
assert compile_source(reconstructed) == artifact
# Separate, explicit evaluation through the existing runtime:
assert execute_sequence(source) == execute_sequence(reconstructed)
assert execute_program(artifact) == execute_sequence(source)
```

The last comparison is a bounded observation for that supplied program, not
proof of arbitrary semantic equivalence. Its transition decisions preserve
the valid state on rejection (3, 3, 7). It does not grant permission to
perform external effects.

## Direct instruction evaluation

`execute_program(artifact)` explicitly evaluates the canonical artifact without
decompiling it or parsing INV source. The complete artifact passes the same
structural validator as decompilation before any transition is evaluated.
The fixed STATE and REQUIRE_GTE instructions establish the initial integer and
invariant. Each REPLACE or SUBTRACT maps directly to its existing INV semantic
object; `inv_runtime.execute_inv_transition_with_receipt` performs the
decision. Every decision's resulting state becomes the next current state,
including preserved state after rejection. The return type is the existing
`INVSequenceResult`; an invalid initial state raises the existing
`InvariantViolation`. No result is returned for malformed artifacts.

The signed 64-bit input-operand bounds and at most 64 transitions remain
unchanged. The runtime uses existing exact integer arithmetic, not fixed-width
arithmetic: candidate and resulting state values can exceed the operand range.
At this bound even the maximum repeated addition induced by subtracting the
minimum operand remains finite (at most 71 signed bits). No branches, loops
in the instruction format, function calls or machine instructions are added.
The equivalence tests share the existing INV runtime and do not establish
independent correctness of that runtime or universal equivalence.

## Binary representation (v1)

`pack_program(artifact)` converts complete canonical JSON into a deterministic
binary artifact. `unpack_program(binary)` reconstructs the identical canonical
JSON bytes, including the terminal LF. Both artifact formats are unchanged.
Neither conversion parses source, evaluates instructions or admits an initial
state. Direct binary evaluation is a separate explicit operation.

The binary layout is fixed, with no alignment padding or optional fields:

| Offset | Bytes | Meaning |
| --- | --- | --- |
| 0 | 4 | ASCII magic `HSTK` (hex `48 53 54 4b`) |
| 4 | 1 | Binary codec version, `01` |
| 5 | 1 | Total instruction count, 3–66 inclusive |
| 6 onward | 9 each | One unsigned opcode byte, then one signed 64-bit operand in big-endian two's complement |

| Opcode (hex) | Instruction |
| --- | --- |
| 00 | STATE |
| 01 | REQUIRE_GTE |
| 02 | REPLACE |
| 03 | SUBTRACT |

Total size is exactly 6 + 9 times the instruction count (33–600 bytes).
Unknown magic/version/opcodes, invalid count/order, truncated records, trailing
bytes, oversized inputs and noncanonical JSON supplied to pack are rejected.
Both decoders use the same instruction schema, order and operand validator.
Each also checks its own byte-format constraints before any result is returned.
Fixed-width records encode every allowed operand
without truncation or alternative numeric spellings; the runtime's integer
arithmetic is still not restricted to signed 64 bits.

The example above occupies 51 binary bytes:

```text
4853544b0105
000000000000000005
010000000000000000
030000000000000002
03000000000000000a
020000000000000007
```

The line breaks in this hex illustration are not part of the binary artifact.

```python
from holosim.h_stack import pack_program, unpack_program

binary = pack_program(artifact)
assert unpack_program(binary) == artifact
assert pack_program(unpack_program(binary)) == binary
# Optional, separate evaluation of reconstructed JSON:
assert execute_program(unpack_program(binary)) == execute_program(artifact)
```

JSON and binary are distinct byte artifacts with separate hashes. This is a
compact representation, not a checksum, signature, authenticated container,
native executable, or proof of original source identity. A modified binary can
still describe another valid sequence.

## Direct binary evaluation

`execute_binary_program(binary)` validates the whole binary artifact, including
its header, exact length, all opcode records, operand bounds and instruction
order, before evaluating any transition. There is no source or JSON artifact
reconstruction, unpack call or JSON parse in the binary evaluation API.
Both direct evaluation APIs consume validated instruction tuples in the same
INV evaluation function, preserving exact arithmetic, invalid-initial-state
exceptions, numerical acceptance decisions and receipts.

```python
from holosim.h_stack import execute_binary_program

assert execute_binary_program(binary) == execute_program(artifact)
assert execute_binary_program(binary) == execute_sequence(source)
```

The comparison observes equality for the supplied program using shared INV
semantics; it is not independent validation of INV or a proof for every
possible program. No interpretation of unknown instructions or external
effects is added.

The explicit binary CLI emits a JSON observation of type
`h_stack_binary_execution_observation`, version 1, using the same receipt fields
and denied-authority flags as the existing JSON execution observation. Its
`artifact_sha256` binds the exact binary input bytes. The JSON execution CLI
retains type `h_stack_execution_observation` and its existing JSON hash binding.
Matching receipts do not imply matching input hashes. Neither observation
authenticates an artifact or grants execution authority.

## Command line

The CLI reads bounded stdin and writes result bytes to stdout:
`python -m holosim.h_stack compile`,
`python -m holosim.h_stack decompile`,
`python -m holosim.h_stack execute` (JSON),
`python -m holosim.h_stack pack` (JSON to binary),
`python -m holosim.h_stack unpack` (binary to JSON), or
`python -m holosim.h_stack execute-binary` (binary).
Pack reads at most 16 KiB plus one byte; unpack and execute-binary read at most
600 bytes plus one byte. No operation auto-detects artifact formats.
Only execute and execute-binary evaluate transitions.
Each JSON observation includes the exact input artifact SHA-256,
final state and existing INV receipt data, not an authenticated execution
attestation. It includes an outer `accepted: false`, `truth_claimed: false`,
`write_authority: NONE` and `execution_authority: NONE`. Per-transition
`accepted` means the numerical invariant accepted that candidate, not
permission or admission. Readers must preserve exact JSON integers (not
coerce them to floating-point). Invalid input or an invalid initial state
exits 1 and writes no result bytes. No application data files are created.
For byte-exact output on
Windows, use the Python API with explicitly chosen file paths if persistence
is desired; text pipelines may change encoding or line endings.

## Verification

Tests check known exact artifact bytes, canonical source reconstruction,
parser semantics, existing runtime receipt equality and rejection,
non-execution of the codec, bounds, malformed instructions and fresh-process
CLI behavior. Direct evaluation tests cover receipt equality, no source
round trip, full validation before any transition, invalid initial state,
exact arithmetic and unchanged rejection semantics.
Binary codec tests cover exact bytes, both round trips, signed operand and
count edges, explicit evaluation after unpacking, no parse or execution during
conversion, malformed headers, lengths, opcodes and CLI format separation.
Direct binary evaluation tests cover source/JSON receipt equality, absence of
artifact reconstruction, complete validation before transitions, exact integer
arithmetic, rejection continuity, invalid initial states, deterministic
binary-bound observations and fail-closed CLI format separation.
No claim of complete language coverage, native code generation, arbitrary
artifact identification, authentication or execution authority is made.

`accepted: false`; `write_authority: NONE`; `execution_authority: NONE`.
