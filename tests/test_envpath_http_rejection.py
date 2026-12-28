"""Bounded cleanup of early EnvPath POST rejections, without dispatch."""
import http.client
import json
from pathlib import Path
import re
import socket
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.request import urlopen

from holosim import envpath


class RejectedPostDrainTests(unittest.TestCase):
    def test_drain_is_bounded_and_half_closes_first(self):
        connection = Mock()
        stream = Mock()
        events = []
        connection.shutdown.side_effect = lambda how: events.append(("shutdown", how))
        stream.read1.side_effect = lambda count: (events.append(("read", count)) or b"x" * count)
        with patch.object(envpath.time, "monotonic", return_value=0):
            envpath._finish_rejected_post(connection, stream, 10**12)
        self.assertEqual(events[0], ("shutdown", socket.SHUT_WR))
        sizes = [value for name, value in events if name == "read"]
        self.assertEqual(sum(sizes), max(envpath.MAX_REQUEST_BYTES, envpath.RECOVERY_LIMIT) + 1)
        self.assertLessEqual(max(sizes), 8192)

    def test_deadline_is_absolute_even_with_partial_reads(self):
        connection = Mock()
        stream = Mock()
        stream.read1.return_value = b"x"
        with patch.object(envpath.time, "monotonic", side_effect=[0, .1, .5, 1.1]):
            envpath._finish_rejected_post(connection, stream, 100)
        self.assertEqual(stream.read1.call_count, 2)
        self.assertAlmostEqual(connection.settimeout.call_args_list[0].args[0], .9)
        self.assertAlmostEqual(connection.settimeout.call_args_list[1].args[0], .5)

    def test_peer_eof_or_timeout_stops_cleanup(self):
        for result in (b"", TimeoutError(), ConnectionAbortedError()):
            with self.subTest(result=type(result).__name__):
                connection = Mock()
                stream = Mock()
                if isinstance(result, BaseException):
                    stream.read1.side_effect = result
                else:
                    stream.read1.return_value = result
                envpath._finish_rejected_post(connection, stream, 100)
                stream.read1.assert_called_once_with(100)
        connection = Mock()
        stream = Mock()
        connection.shutdown.side_effect = OSError()
        envpath._finish_rejected_post(connection, stream, 100)
        stream.read1.assert_not_called()


class RejectedPostHTTPTests(unittest.TestCase):
    def test_rejects_before_delayed_body_and_discards_without_dispatch(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            chain = root / "absent" / "memory.jsonl"
            projects = root / "projects.sqlite3"
            server = envpath.make_server(envpath.EnvPathWorkspace(chain), port=0,
                                         projects_file=projects)
            def snapshot():
                return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            before = snapshot()
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            port = server.server_port
            host = f"127.0.0.1:{port}"
            try:
                with urlopen(f"http://{host}", timeout=5) as response:
                    token = re.search(r"token='([^']+)'", response.read().decode()).group(1)
                cases = (
                    ("/api/h-stack", envpath.MAX_REQUEST_BYTES + 1, {}, 400),
                    ("/api/hardware-recovery", envpath.RECOVERY_LIMIT + 1, {}, 400),
                    ("/api/h-stack", 37, {"X-EnvPath-Token": "bad"}, 403),
                    ("/api/h-stack", 37, {"Origin": "https://foreign.example"}, 403),
                    ("/api/h-stack", 37, {"Content-Type": "text/plain"}, 400),
                    ("/api/h-stack", 37, {"Host": "foreign.example"}, 403),
                    ("/api/h-stack", 37, {"Content-Length": "invalid"}, 400),
                    ("/api/h-stack", 37, {"Transfer-Encoding": "chunked"}, 400),
                )
                original = envpath._finish_rejected_post
                for route, size, extra, status in cases:
                    with self.subTest(route=route, size=size, status=status, extra=tuple(extra)):
                        consumed = []
                        finished = threading.Event()
                        def observe(connection, stream, budget):
                            class CountingReader:
                                def read1(self, count):
                                    chunk = stream.read1(count)
                                    consumed.append(len(chunk))
                                    return chunk
                            try:
                                original(connection, CountingReader(), budget)
                            finally:
                                finished.set()
                        with patch.object(envpath, "_finish_rejected_post", side_effect=observe), \
                             patch.object(envpath, "_h_stack_request", side_effect=AssertionError("rejected dispatch")), \
                             patch.object(envpath, "recovery_request", side_effect=AssertionError("rejected dispatch")):
                            client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                            try:
                                headers = {"Host": host, "Content-Type": "application/json",
                                           "X-EnvPath-Token": token, "Content-Length": str(size), **extra}
                                client.putrequest("POST", route, skip_host=True, skip_accept_encoding=True)
                                for key, value in headers.items():
                                    client.putheader(key, value)
                                client.endheaders()
                                # HTTPConnection.getresponse closes its socket for HTTP/1.0;
                                # retain the original socket and read through HTTPResponse directly.
                                response = http.client.HTTPResponse(client.sock)
                                response.begin()
                                self.assertEqual(response.status, status)
                                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                                self.assertEqual(set(json.loads(response.read())), {"error"})
                                response.close()
                                # Send only after the rejection has been received.
                                client.sock.sendall(b"x" * size)
                                client.sock.shutdown(socket.SHUT_WR)
                                self.assertTrue(finished.wait(5))
                                self.assertEqual(sum(consumed), size)
                            finally:
                                client.close()
                self.assertEqual(snapshot(), before)
                self.assertFalse(chain.parent.exists())
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
