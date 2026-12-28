"""Bounded operator H-Stack route; no model or persistence authority."""

import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from holosim import h_stack
from holosim.envpath import AUTHORITY, EnvPathError, EnvPathWorkspace, _h_stack_request, make_server

SOURCE = "state 5\ninvariant state >= 0\ntransition subtract 2\ntransition subtract 10\ntransition 7\n"
JSON = h_stack.compile_source(SOURCE)
BINARY = h_stack.pack_program(JSON)


def request(operation, value):
    return _h_stack_request(json.dumps({"operation": operation, "input": value}).encode("utf-8"))


class EnvPathHStackTests(unittest.TestCase):
    def test_all_operations_preserve_exact_bytes_and_hashes(self):
        for operation, value, original, expected, kind in (
            ("compile", SOURCE, SOURCE.encode(), JSON, "json"),
            ("decompile", JSON.decode(), JSON, SOURCE.encode(), "source"),
            ("pack", JSON.decode(), JSON, BINARY, "hex"),
            ("unpack", BINARY.hex().upper(), BINARY, JSON, "json"),
            ("execute", JSON.decode(), JSON, h_stack._execution_output(JSON), "observation"),
            ("execute-binary", BINARY.hex(), BINARY, h_stack._execution_output(BINARY, binary=True), "observation"),
        ):
            with self.subTest(operation=operation):
                result = request(operation, value)
                self.assertEqual(result, {
                    "operation": operation, "output_format": kind,
                    "output": expected.hex() if kind == "hex" else expected.decode("ascii"),
                    "input_bytes": len(original), "input_sha256": hashlib.sha256(original).hexdigest(),
                    "output_bytes": len(expected), "output_sha256": hashlib.sha256(expected).hexdigest(),
                    **AUTHORITY,
                })

    def test_exact_large_integers_stay_in_text(self):
        source = f"state {h_stack.MAX_OPERAND}\ninvariant state >= 0\ntransition subtract -1\n"
        compiled = request("compile", source)
        binary = request("pack", compiled["output"])
        observed = request("execute-binary", binary["output"])
        self.assertIs(type(observed["output"]), str)
        self.assertEqual(json.loads(observed["output"])["final_state"], 2**63)
        self.assertIn('"final_state":9223372036854775808', observed["output"])
        self.assertNotIn("final_state", observed)

    def test_conversions_do_not_evaluate(self):
        with patch("holosim.h_stack._execute_instructions", side_effect=AssertionError("evaluation forbidden")):
            self.assertEqual(request("compile", SOURCE)["output"], JSON.decode())
            self.assertEqual(request("decompile", JSON.decode())["output"], SOURCE)
            self.assertEqual(request("pack", JSON.decode())["output"], BINARY.hex())
            self.assertEqual(request("unpack", BINARY.hex())["output"], JSON.decode())

    def test_malformed_request_and_artifacts_fail_closed(self):
        for raw in (
            b"[]", b"{}", b"\xff", b'{"operation":"compile","operation":"pack","input":"x"}',
            b'{"operation":"compile","input":"x","authority":"write"}',
            b'{"operation":[],"input":"x"}', b'{"operation":"compile","input":7}',
            b"[" * 2000 + b"]" * 2000,
        ):
            with self.subTest(length=len(raw)):
                with self.assertRaises(EnvPathError):
                    _h_stack_request(raw)
        for operation, value in (
            ("unknown", SOURCE), ("compile", ""),
            ("compile", " " * (h_stack.MAX_SOURCE_BYTES + 1)),
            ("compile", "\ud800"), ("execute", JSON.decode().rstrip()),
            ("pack", JSON.decode().replace('"version":1', '"version":true')),
            ("decompile", "é"), ("unpack", "0x" + BINARY.hex()),
            ("execute-binary", BINARY.hex() + " "), ("unpack", "abc"),
            ("execute-binary", "00" * (h_stack.MAX_BINARY_BYTES + 1)),
            ("execute-binary", BINARY.hex()[:-2]),
            ("execute-binary", JSON.decode()), ("execute", BINARY.hex()),
            ("execute", h_stack.compile_source("state -1\ninvariant state >= 0\ntransition 7").decode()),
        ):
            with self.subTest(operation=operation):
                with self.assertRaises(EnvPathError):
                    request(operation, value)

    def test_http_guards_and_no_storage_or_model_effects(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            chain = root / "absent" / "memory.jsonl"
            projects = root / "projects.sqlite3"
            def denied(*args, **kwargs):
                raise AssertionError("model must not be called")
            server = make_server(EnvPathWorkspace(chain), port=0,
                                 projects_file=projects, transport=denied)
            # Read the pre-request filesystem snapshot after server setup.
            def snapshot():
                return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            before = snapshot()
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(base, timeout=5) as response:
                    token = re.search(r"token='([^']+)'", response.read().decode()).group(1)
                def post(raw, **extra):
                    headers = {"Content-Type": "application/json", "X-EnvPath-Token": token, **extra}
                    return urlopen(Request(base + "/api/h-stack", raw, headers, method="POST"), timeout=5)
                raw = json.dumps({"operation": "execute-binary", "input": BINARY.hex()}).encode()
                with post(raw) as response:
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                    self.assertEqual(json.load(response), request("execute-binary", BINARY.hex()))
                for payload, headers, code in (
                    (raw, {"X-EnvPath-Token": ""}, 403),
                    (raw, {"Origin": "https://foreign.example"}, 403),
                    (raw, {"Host": "attacker.example"}, 403),
                    (raw, {"Content-Type": "text/plain"}, 400),
                    (b'{"operation":"compile","input":"x","input":"y"}', {}, 400),
                    (b"x" * (64 * 1024 + 1), {}, 400),
                    (b'{"operation":"execute-binary","input":"00"}', {}, 400),
                ):
                    with self.subTest(code=code):
                        with self.assertRaises(HTTPError) as rejected:
                            post(payload, **headers)
                        with rejected.exception as failure:
                            self.assertEqual(failure.code, code)
                            self.assertNotIn("output", json.load(failure))
                self.assertEqual(snapshot(), before)
                self.assertFalse(chain.parent.exists())
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_h_stack_not_exposed_as_model_tool(self):
        from holosim.envpath import TOOLS, dispatch
        self.assertNotIn("h_stack", json.dumps(TOOLS))
        self.assertNotIn("execute-binary", json.dumps(TOOLS))
        with TemporaryDirectory() as directory:
            work = EnvPathWorkspace(Path(directory) / "memory.jsonl")
            with self.assertRaises(EnvPathError):
                dispatch(work, {}, "h_stack", {"operation": "execute-binary", "input": BINARY.hex()})


if __name__ == "__main__":
    unittest.main()
