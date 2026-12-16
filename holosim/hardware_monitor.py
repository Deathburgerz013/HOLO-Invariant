"""One local sample per explicit request. No scheduler or retained history."""

import ctypes
from datetime import datetime, timezone
from pathlib import Path
import platform
import shutil
import time

from holosim.hardware_inventory import _capacity, _linux, _query
from holosim.hardware_requirements import _FLAGS


class _Memory(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
                ("other", ctypes.c_uint64 * 5)]


def _windows_memory(kernel):
    info = _Memory()
    info.length = ctypes.sizeof(info)
    if kernel.GlobalMemoryStatusEx(ctypes.byref(info)):
        return _capacity(info.total, info.available)
    return _capacity(None, None)


def _windows_ticks(kernel):
    idle, system, user = (ctypes.c_uint64() for _ in range(3))
    if kernel.GetSystemTimes(ctypes.byref(idle), ctypes.byref(system), ctypes.byref(user)):
        # Kernel time includes idle time.
        return system.value + user.value, idle.value


def _linux_ticks():
    with Path("/proc/stat").open("rb") as stream:
        fields = stream.readline(1024).split()
    if fields[:1] != [b"cpu"] or len(fields) < 9:
        return None
    values = [int(v) for v in fields[1:9]]  # guest ticks already counted
    if min(values) >= 0:
        return sum(values), values[3] + values[4]


def _cpu(read):
    try:
        first = read()
        if first is None:
            return None
        time.sleep(0.25)
        last = read()
        if last is None:
            return None
        elapsed, idle = (end - start for start, end in zip(first, last))
        if elapsed > 0 and 0 <= idle <= elapsed:
            return round(100 * (elapsed - idle) / elapsed, 2)
    except (OSError, ValueError):
        pass
    return None


def _number(text):
    text = text.strip()
    if text.isascii() and text.isdecimal() and len(text) <= 12:
        return int(text)


def _gpu(executable):
    # Scope stays fixed to device index zero, including on multi-GPU hosts.
    output = _query(executable, "--id=0", "--query-gpu=utilization.gpu,memory.total,memory.free",
                    "--format=csv,noheader,nounits").strip()
    fields = output.split(",")
    if len(fields) != 3 or len(output.splitlines()) != 1:
        return None, _capacity(None, None)
    load, total, free = map(_number, fields)
    return (load if load is not None and load <= 100 else None), _capacity(total, free, 1024**2)


def sample():
    system = platform.system()
    cpu = gpu = executable = None
    ram = vram = _capacity(None, None)
    if system == "Windows":
        kernel = ctypes.windll.kernel32
        cpu = _cpu(lambda: _windows_ticks(kernel))
        ram = _windows_memory(kernel)
        directory = ctypes.create_unicode_buffer(32768)
        if 0 < kernel.GetSystemDirectoryW(directory, len(directory)) < len(directory):
            executable = Path(directory.value) / "nvidia-smi.exe"
    elif system == "Linux":
        cpu = _cpu(_linux_ticks)
        ram = _linux(Path("/proc")).get("ram", ram)
        executable = Path("/usr/bin/nvidia-smi")
    try:
        disk = shutil.disk_usage(".")
        volume = _capacity(disk.total, disk.free)
    except OSError:
        volume = _capacity(None, None)
    if executable is not None:
        gpu, vram = _gpu(executable)
    return dict(type="hardware_sample", version=1, completed_utc=datetime.now(timezone.utc).isoformat(),
                cpu_percent=cpu, gpu_percent=gpu, gpu_index=0, ram=ram, vram=vram,
                working_volume=volume, check="OBSERVATION_ONLY", **_FLAGS)
