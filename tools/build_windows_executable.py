"""Build a Windows onedir distribution in a new, explicit external folder."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys


def build(output: Path) -> Path:
    if sys.platform != "win32":
        raise ValueError("A Windows Python environment is required for this build.")
    root = Path(__file__).resolve().parents[1]
    if not output.is_absolute():
        raise ValueError("Build output must be an absolute path.")
    output = output.resolve()
    if output.is_relative_to(root):
        raise ValueError("Build output must be outside the repository.")
    output.mkdir(parents=False, exist_ok=False)
    temp = output / "temp"
    temp.mkdir()
    environment = {**os.environ, "PYINSTALLER_CONFIG_DIR": str(output / "cache"),
                   "TEMP": str(temp), "TMP": str(temp), "TMPDIR": str(temp)}
    # No dependency installation or source-data collection in this recipe.
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--onedir", "--console", "--noupx",
         "--name", "HoloSim", "--paths", str(root),
         "--distpath", str(output / "dist"), "--workpath", str(output / "work"),
         "--specpath", str(output), str(root / "holosim" / "windows_launcher.py")],
        cwd=output, env=environment, check=True,
    )
    bundle = output / "dist" / "HoloSim"
    executable = bundle / "HoloSim.exe"
    if not executable.is_file() or not (bundle / "_internal").is_dir():
        raise RuntimeError("Expected Windows onedir output is missing.")
    shutil.copyfile(root / "LICENSE", bundle / "LICENSE")
    return executable


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(build(args.output))
        return 0
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Build failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
