"""Source-level packaging checks, not simulated claims of installed execution."""
from pathlib import Path
import re
import struct
import tempfile
import unittest
from unittest.mock import patch

from tools import build_windows_installer as installer


def synthetic_x64(path):
    header = bytearray(64)
    header[:2] = b"MZ"
    struct.pack_into("<I", header, 60, 64)
    path.write_bytes(header + b"PE\0\0\x64\x86")


class InstallerRecipeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.output = self.root / "output"
        self.compiler = self.root / "ISCC.exe"
        self.compiler.write_bytes(b"synthetic compiler")

    def fresh_bundle(self, output):
        bundle = output / "dist" / "HoloSim"
        (bundle / "_internal").mkdir(parents=True)
        synthetic_x64(bundle / "HoloSim.exe")
        (bundle / "LICENSE").write_bytes(b"test license")
        (bundle / "_internal" / "python313.dll").write_bytes(b"synthetic runtime")
        return bundle / "HoloSim.exe"

    def test_non_windows_refuses_without_output(self):
        with patch.object(installer.sys, "platform", "linux"):
            with self.assertRaises(ValueError):
                installer.build(self.output, self.compiler, "0.4.9")
        self.assertFalse(self.output.exists())

    def test_validates_arguments_before_creating_output(self):
        with patch.object(installer.sys, "platform", "win32"):
            for output, compiler, version in (
                (Path("relative"), self.compiler, "0.4.9"),
                (self.output, self.root / "missing.exe", "0.4.9"),
                (self.output, self.compiler, '0.4.9"\n[Run]'),
                (Path(installer.__file__).resolve().parents[1] / "output",
                 self.compiler, "0.4.9"),
            ):
                with self.subTest(output=output, compiler=compiler, version=version):
                    with self.assertRaises(ValueError):
                        installer.build(output, compiler, version)
        self.assertFalse(self.output.exists())

    def test_fresh_build_compiles_only_generated_recipe(self):
        def fake_compile(command, **kwargs):
            script = self.output / "HoloSim.iss"
            self.assertEqual(command, [str(self.compiler), str(script)])
            self.assertEqual(kwargs["cwd"], self.output)
            self.assertEqual(kwargs["env"]["TEMP"], str(self.output / "temp"))
            self.assertTrue(kwargs["check"])
            generated = script.read_text(encoding="utf-8-sig")
            self.assertRegex(generated, r'^#define ReleaseId "[a-f0-9]{32}"\n')
            self.assertIn('#define DisplayVersion "0.4.9"', generated)
            self.assertNotIn(str(self.root), generated)
            result = self.output / "installer" / "HoloSimSetup.exe"
            result.parent.mkdir()
            result.write_bytes(b"synthetic installer")

        with (patch.object(installer.sys, "platform", "win32"),
              patch.object(installer, "build_onedir", side_effect=self.fresh_bundle) as build,
              patch.object(installer.subprocess, "run", side_effect=fake_compile) as compile):
            self.assertEqual(installer.build(self.output, self.compiler, "0.4.9").read_bytes(),
                             b"synthetic installer")
            build.assert_called_once_with(self.output / "onedir")
            compile.assert_called_once()
            with self.assertRaises(FileExistsError):
                installer.build(self.output, self.compiler, "0.4.9")
            compile.assert_called_once()

    def test_unexpected_configuration_or_data_rejected_before_compilation(self):
        for name in ("HoloSim.json", "_internal/memory.jsonl", "_internal/projects.sqlite3"):
            with self.subTest(name=name):
                output = self.root / re.sub(r"[^a-zA-Z0-9]", "-", name)
                def unsafe_build(path):
                    executable = self.fresh_bundle(path)
                    (executable.parent / name).write_bytes(b"private data")
                    return executable

                with (patch.object(installer.sys, "platform", "win32"),
                      patch.object(installer, "build_onedir", side_effect=unsafe_build),
                      patch.object(installer.subprocess, "run") as compile):
                    with self.assertRaises(ValueError):
                        installer.build(output, self.compiler, "0.4.9")
                    compile.assert_not_called()

    def test_wrong_pe_machine_refused(self):
        executable = self.fresh_bundle(self.root / "fixture")
        binary = bytearray(executable.read_bytes())
        binary[-2:] = b"\x4c\x01"
        executable.write_bytes(binary)
        with self.assertRaisesRegex(ValueError, "x64"):
            installer._validate_bundle(executable.parent)

    def test_compiler_success_without_installer_is_not_success(self):
        with (patch.object(installer.sys, "platform", "win32"),
              patch.object(installer, "build_onedir", side_effect=self.fresh_bundle),
              patch.object(installer.subprocess, "run")):
            with self.assertRaisesRegex(RuntimeError, "expected executable"):
                installer.build(self.output, self.compiler, "0.4.9")

    def test_recipe_limits_payload_and_has_no_data_deletion_or_autorun(self):
        script = Path(installer.__file__).with_name("HoloSim.iss").read_text()
        payload = script.split("[Files]\n", 1)[1].split("[Icons]\n", 1)[0]
        files = [line for line in payload.splitlines() if line.startswith("Source:")]
        self.assertEqual(len(files), 3)
        self.assertTrue(all('Source: "onedir\\dist\\HoloSim\\' in line for line in files))
        self.assertTrue(all('{app}\\releases\\{#ReleaseId}' in line for line in files))
        self.assertNotIn("HoloSim.json", payload)
        for section in ("InstallDelete", "UninstallDelete", "Run", "UninstallRun", "Registry"):
            self.assertNotIn(f"[{section}]", script)
        self.assertIn("PrivilegesRequired=lowest", script)
        self.assertIn("UninstallLogMode=append", script)
        self.assertIn("SetupMutex=", script)
        self.assertIn("GetPreviousData('ConfigPath', '')", script)
        self.assertIn("SelectedConfig := P", script)
        self.assertIn("PrepareToInstall", script)
        self.assertIn('Parameters: "--config ""{code:ConfigPath}"""', script)
        self.assertIn("CloseApplications=no", script)
        self.assertNotIn("DeleteFile(", script)
        self.assertNotIn("DelTree(", script)


if __name__ == "__main__":
    unittest.main()
