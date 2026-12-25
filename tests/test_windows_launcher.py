"""Source-level launcher and build-recipe checks; not a frozen PE smoke test."""
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from holosim import envpath, windows_launcher
from tools import build_windows_executable


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bundle = self.root / "app"
        self.bundle.mkdir()
        self.chain = self.root / "memory.jsonl"
        self.chain.write_bytes(b"original chain bytes")
        self.projects = self.root / "data" / "projects.sqlite3"
        self.config = self.bundle / "HoloSim.json"
        self.value = {"chain_file": str(self.chain), "projects_file": str(self.projects),
                      "model": "llama3.2:1b", "port": 8767}

    def write_config(self, **changes):
        self.config.write_text(json.dumps({**self.value, **changes}), encoding="utf-8")
        return self.config

    def test_explicit_storage_and_no_implicit_creation(self):
        config = self.write_config()
        raw = config.read_bytes()
        args = windows_launcher.launch_arguments(config, self.bundle)
        self.assertEqual(args, [
            f"--chain-file={self.chain.resolve()}",
            f"--projects-file={self.projects.resolve()}",
            "--model=llama3.2:1b", "--port=8767"])
        self.assertEqual(config.read_bytes(), raw)
        self.assertEqual(self.chain.read_bytes(), b"original chain bytes")
        self.assertFalse(self.projects.parent.exists())

    def test_frozen_default_is_next_to_executable_not_cwd(self):
        self.write_config()
        with (patch.object(windows_launcher.sys, "frozen", True, create=True),
              patch.object(windows_launcher.sys, "executable", str(self.bundle / "HoloSim.exe")),
              patch.object(envpath, "main") as launch):
            self.assertEqual(windows_launcher.main(["--no-browser"]), 0)
        launch.assert_called_once_with([
            f"--chain-file={self.chain.resolve()}",
            f"--projects-file={self.projects.resolve()}",
            "--model=llama3.2:1b", "--port=8767", "--no-browser"])

    def test_explicit_internet_opt_in(self):
        config = self.write_config(internet_search="searxng", searxng_port=8080,
                                   internet_open=True)
        args = windows_launcher.launch_arguments(config, self.bundle)
        self.assertEqual(args[-3:], ["--internet-search=searxng",
                                    "--searxng-port=8080", "--internet-open"])

    def test_invalid_configuration_rejected_before_launch(self):
        for changes in (
            {"chain_file": "relative.jsonl"},
            {"chain_file": str(self.bundle / "memory.jsonl")},
            {"projects_file": str(self.bundle / "projects.sqlite3")},
            {"projects_file": str(self.chain)},
            {"port": True}, {"port": 0}, {"port": 65536},
            {"model": ""}, {"model": "bad\nmodel"},
            {"internet_open": "true"}, {"internet_search": "unknown"},
            {"searxng_port": 8080}, {"unknown": True},
        ):
            with self.subTest(changes=changes):
                config = self.write_config(**changes)
                with self.assertRaises(ValueError):
                    windows_launcher.launch_arguments(config, self.bundle)
        self.assertEqual(self.chain.read_bytes(), b"original chain bytes")

    def test_missing_duplicate_and_oversized_config(self):
        with patch.object(envpath, "main") as launch:
            self.assertEqual(windows_launcher.main(["--config", str(self.config),
                                                    "--no-browser"]), 1)
            launch.assert_not_called()
        for raw in (b'{"model":"a","model":"b"}', b" " * 8193):
            self.config.write_bytes(raw)
            with self.assertRaises(ValueError):
                windows_launcher.launch_arguments(self.config, self.bundle)

    def test_occupied_workspace_port_refused_and_original_server_responds(self):
        workspace = envpath.EnvPathWorkspace(self.chain)
        with envpath.make_server(workspace, port=0, projects_file=self.projects) as first:
            host, port = first.server_address
            if os.name == "nt":
                self.assertFalse(first.socket.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR))
                self.assertTrue(first.socket.getsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE))
                # Even a legacy server requesting address reuse must not take the listener.
                with self.assertRaises(OSError):
                    with ThreadingHTTPServer((host, port), BaseHTTPRequestHandler):
                        pass
            self.write_config(port=port)
            with patch.object(envpath.webbrowser, "open") as browser:
                self.assertEqual(windows_launcher.main(["--config", str(self.config),
                                                        "--no-browser"]), 1)
                browser.assert_not_called()
            worker = threading.Thread(target=first.serve_forever, daemon=True)
            worker.start()
            try:
                connection = http.client.HTTPConnection(host, port, timeout=3)
                try:
                    connection.request("GET", "/")
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertIn(b"EnvPath", response.read())
                finally:
                    connection.close()
            finally:
                first.shutdown()
                worker.join(timeout=3)
            self.assertFalse(worker.is_alive())
        self.assertEqual(self.chain.read_bytes(), b"original chain bytes")
        self.assertFalse(self.projects.exists())

    def test_existing_envpath_main_receives_explicit_paths_and_closes(self):
        args = windows_launcher.launch_arguments(self.write_config(), self.bundle)
        server = Mock()
        server.server_address = ("127.0.0.1", 8767)
        server.serve_forever.side_effect = KeyboardInterrupt
        with (patch.object(envpath, "make_server", return_value=server) as make,
              patch.object(envpath.webbrowser, "open") as browser):
            envpath.main([*args, "--no-browser"])
        workspace = make.call_args.args[0]
        self.assertEqual(workspace.chain_path, self.chain.resolve())
        self.assertEqual(make.call_args.kwargs["projects_file"], self.projects.resolve())
        self.assertEqual(make.call_args.kwargs["port"], 8767)
        self.assertEqual(make.call_args.kwargs["model"], "llama3.2:1b")
        server.server_close.assert_called_once()
        browser.assert_not_called()
        self.assertFalse(self.projects.exists())


class BuildRecipeTests(unittest.TestCase):
    def test_non_windows_rejects_before_output_creation(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "build"
            with patch.object(build_windows_executable.sys, "platform", "linux"):
                with self.assertRaises(ValueError):
                    build_windows_executable.build(output)
            self.assertFalse(output.exists())

    def test_fresh_external_build_with_no_data_collection(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "build"

            def fake_run(command, **kwargs):
                self.assertEqual(command[:3], [build_windows_executable.sys.executable,
                                               "-m", "PyInstaller"])
                self.assertIn("--onedir", command)
                self.assertIn("--console", command)
                self.assertNotIn("--add-data", command)
                self.assertEqual(kwargs["cwd"], output.resolve())
                self.assertEqual(kwargs["env"]["TEMP"], str(output.resolve() / "temp"))
                self.assertTrue(kwargs["check"])
                bundle = output / "dist" / "HoloSim"
                (bundle / "_internal").mkdir(parents=True)
                (bundle / "HoloSim.exe").write_bytes(b"synthetic output")

            with (patch.object(build_windows_executable.sys, "platform", "win32"),
                  patch.object(build_windows_executable.subprocess, "run",
                               side_effect=fake_run) as run):
                result = build_windows_executable.build(output)
                self.assertEqual(result.read_bytes(), b"synthetic output")
                self.assertTrue((result.parent / "LICENSE").is_file())
                with self.assertRaises(FileExistsError):
                    build_windows_executable.build(output)
                run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
