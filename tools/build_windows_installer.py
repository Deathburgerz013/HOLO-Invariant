"""Compile a Windows installer from a fresh, isolated HoloSim onedir build."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
from uuid import uuid4

if __package__:
    from .build_windows_executable import build as build_onedir
else:
    from build_windows_executable import build as build_onedir


def _x64_executable(path: Path) -> bool:
    """Check PE machine identity, not publisher authenticity."""
    with path.open("rb") as stream:
        header = stream.read(64)
        if len(header) != 64 or header[:2] != b"MZ":
            return False
        offset = struct.unpack_from("<I", header, 60)[0]
        stream.seek(offset)
        return stream.read(6) == b"PE\0\0\x64\x86"


def _validate_bundle(bundle: Path) -> None:
    if {p.name for p in bundle.iterdir()} != {"HoloSim.exe", "LICENSE", "_internal"}:
        raise ValueError("Unexpected generated bundle contents.")
    if not (bundle / "_internal").is_dir() or not (bundle / "LICENSE").is_file():
        raise ValueError("Incomplete generated bundle.")
    for path in (bundle, *bundle.rglob("*")):
        info = path.lstat()
        if path.is_symlink() or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Linked bundle entries are not supported.")
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
            raise ValueError("Unexpected bundle entry type.")
        if (path.name.lower() == "holosim.json"
                or path.suffix.lower() in {".jsonl", ".sqlite", ".sqlite3", ".db", ".db-wal", ".db-shm", ".db-journal",
                                          ".sqlite-wal", ".sqlite-shm", ".sqlite-journal",
                                          ".sqlite3-wal", ".sqlite3-shm", ".sqlite3-journal"}):
            raise ValueError("Configuration or data file found in generated bundle.")
    if not _x64_executable(bundle / "HoloSim.exe"):
        raise ValueError("Expected an x64 Windows executable.")


def build(output: Path, compiler: Path, version: str) -> Path:
    if sys.platform != "win32":
        raise ValueError("A Windows Python environment is required.")
    root = Path(__file__).resolve().parents[1]
    if not output.is_absolute() or not compiler.is_absolute():
        raise ValueError("Output and compiler paths must be absolute.")
    output, compiler = output.resolve(), compiler.resolve()
    if output.is_relative_to(root):
        raise ValueError("Installer output must be outside the repository.")
    if compiler.name.lower() != "iscc.exe" or not compiler.is_file():
        raise ValueError("Select an installed Inno Setup ISCC.exe compiler.")
    if not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,3}", version):
        raise ValueError("Specify a numeric display version (for example 0.4.9).")
    output.mkdir(parents=False, exist_ok=False)
    temp = output / "temp"
    temp.mkdir()
    executable = build_onedir(output / "onedir")
    expected = output / "onedir" / "dist" / "HoloSim" / "HoloSim.exe"
    if executable != expected:
        raise RuntimeError("Unexpected fresh build location.")
    _validate_bundle(executable.parent)
    release = uuid4().hex
    template = (root / "tools" / "HoloSim.iss").read_text(encoding="utf-8")
    script = output / "HoloSim.iss"
    script.write_text(f'#define ReleaseId "{release}"\n#define DisplayVersion "{version}"\n'
                      + template, encoding="utf-8-sig")
    environment = {**os.environ, "TEMP": str(temp), "TMP": str(temp), "TMPDIR": str(temp)}
    subprocess.run([str(compiler), str(script)], cwd=output, env=environment, check=True)
    result = output / "installer" / "HoloSimSetup.exe"
    if not result.is_file() or result.stat().st_size == 0:
        raise RuntimeError("Installer compiler did not produce the expected executable.")
    print(f"Build directory identity: {release}")
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--version", required=True, help="Operator-supplied display version")
    args = parser.parse_args(argv)
    try:
        print(build(args.output, args.compiler, args.version))
        return 0
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Installer build failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
