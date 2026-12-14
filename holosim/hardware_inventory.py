"""Read-only, point-in-time inventory. Run with python -m holosim.hardware_inventory."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess

from holosim.performance import _environment_identity


# Fixed local queries only. No operator text enters PowerShell.
_CIM = r"""
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$cpu = @(Get-CimInstance -ClassName Win32_Processor -Property Name,NumberOfCores -ErrorAction SilentlyContinue |
    Select-Object Name,NumberOfCores)
$mem = Get-CimInstance -ClassName Win32_OperatingSystem -Property TotalVisibleMemorySize,FreePhysicalMemory -ErrorAction SilentlyContinue
$gpu = @(Get-CimInstance -ClassName Win32_VideoController -Property Name -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty Name)
@{cpu=$cpu; total=$mem.TotalVisibleMemorySize; available=$mem.FreePhysicalMemory; gpu=$gpu} |
    ConvertTo-Json -Depth 4 -Compress
"""


def _query(executable: Path, *args: str) -> str:
    try:
        run = subprocess.run(
            [str(executable), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=15, check=True, shell=False,
        )
        return run.stdout.decode("utf-8-sig")
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


def _capacity(total, available, unit=1):
    if type(total) is not int or total <= 0:
        total = None
    if type(available) is not int or available < 0:
        available = None
    if total is not None and available is not None and available > total:
        available = None
    return {
        "total_bytes": total * unit if total is not None else None,
        "available_bytes": available * unit if available is not None else None,
        "available_percent": round(100 * available / total, 2)
        if total and available is not None else None,
    }


def _names(items):
    if isinstance(items, list):
        return [s.strip() for s in items if isinstance(s, str) and s.strip()] or None
    return None


def _windows(directory: Path) -> dict:
    shell = directory / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    try:
        data = json.loads(_query(shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _CIM))
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    cpus = data.get("cpu")
    if not isinstance(cpus, list):
        cpus = []
    cores = [cpu.get("NumberOfCores") for cpu in cpus if isinstance(cpu, dict)]
    complete = cores and len(cores) == len(cpus) and all(type(n) is int and n > 0 for n in cores)
    return {
        "physical_cores": sum(cores) if complete else None,
        "cpu_models": _names([cpu.get("Name") for cpu in cpus if isinstance(cpu, dict)]),
        "display_adapters": _names(data.get("gpu")),
        "ram": _capacity(data.get("total"), data.get("available"), 1024),
    }


def _linux(proc: Path) -> dict:
    result = {}
    try:
        memory = {}
        for line in (proc / "meminfo").read_text().splitlines():
            fields = line.split()
            if len(fields) == 3 and fields[0] in ("MemTotal:", "MemAvailable:") and fields[2] == "kB":
                memory[fields[0]] = int(fields[1])
        result["ram"] = _capacity(memory.get("MemTotal:"), memory.get("MemAvailable:"), 1024)
    except (OSError, ValueError):
        pass
    try:
        blocks = (proc / "cpuinfo").read_text().strip().split("\n\n")
        cpus = [dict(tuple(part.strip() for part in line.split(":", 1))
                     for line in block.splitlines() if ":" in line) for block in blocks]
        models = _names([cpu.get("model name") for cpu in cpus])
        result["cpu_models"] = sorted(set(models)) if models else None
        if all(cpu.get(k, "").isdigit() for cpu in cpus for k in ("physical id", "core id")):
            result["physical_cores"] = len({(cpu["physical id"], cpu["core id"]) for cpu in cpus})
    except (OSError, ValueError):
        pass
    return result


def _nvidia(executable: Path):
    output = _query(executable, "--query-gpu=name,memory.total,memory.free",
                    "--format=csv,noheader,nounits")
    devices = []
    for row in csv.reader(output.splitlines(), skipinitialspace=True):
        if len(row) != 3 or not row[0].strip():
            return None
        sizes = [int(v) if v.isascii() and v.isdigit() and len(v) <= 12 else None for v in row[1:]]
        devices.append({"name": row[0].strip(), "memory": _capacity(*sizes, unit=1024**2)})
    return devices or None


def inventory() -> dict:
    env = _environment_identity()
    system = env["operating_system"]
    observed = {}
    devices = None
    if system == "Windows":
        import ctypes

        buffer = ctypes.create_unicode_buffer(32768)
        length = ctypes.windll.kernel32.GetSystemDirectoryW(buffer, len(buffer))
        if 0 < length < len(buffer):
            directory = Path(buffer.value)
            observed = _windows(directory)
            devices = _nvidia(directory / "nvidia-smi.exe")
    elif system == "Linux":
        observed = _linux(Path("/proc"))
        devices = _nvidia(Path("/usr/bin/nvidia-smi"))
    try:
        usage = shutil.disk_usage(".")
        storage = _capacity(usage.total, usage.free)
    except OSError:
        storage = _capacity(None, None)
    return {
        "type": "hardware_inventory",
        "version": 1,
        "completed_utc": datetime.now(timezone.utc).isoformat(),
        "os": system or None,
        "release": env["operating_system_release"] or None,
        "architecture": env["machine"] or None,
        "cpu_models": observed.get("cpu_models"),
        "physical_cores": observed.get("physical_cores"),
        "logical_processors": os.cpu_count(),
        "ram": observed.get("ram", _capacity(None, None)),
        "working_volume": storage,
        "display_adapters": observed.get("display_adapters"),
        "nvidia_smi": devices,
        "interpretation_notice": (
            "Null means UNKNOWN. OS-visible capacity only. Available values may change. "
            "No workload performance, hardware sufficiency or complete device coverage inferred."
        ),
        "accepted": False,
        "truth_claimed": False,
        "write_authority": "NONE",
        "execution_authority": "NONE",
    }


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2, allow_nan=False))
