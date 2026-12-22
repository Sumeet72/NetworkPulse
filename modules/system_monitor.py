"""Reads CPU, memory, disk and uptime information with psutil."""

import os
import platform
import time
from dataclasses import dataclass

import psutil


@dataclass
class SystemSample:
    """One reading of the system's resources. None means 'not available'."""

    cpu_percent: float
    cpu_per_core: list[float]
    ram_percent: float
    ram_used: int
    ram_available: int
    ram_total: int
    disk_percent: float | None
    disk_used: int | None
    disk_total: int | None
    disk_read_bytes: int | None
    disk_write_bytes: int | None


def get_disk_path() -> str:
    """Return the system drive: 'C:\\' style on Windows, '/' on Linux and macOS."""
    if platform.system() == "Windows":
        return os.environ.get("SystemDrive", "C:") + "\\"
    return "/"


def prime_cpu_counters() -> None:
    """
    Take a throw-away CPU reading.

    psutil calculates CPU % by comparing CPU time between two calls, so the
    first call always returns a meaningless 0.0. We call it once and ignore it.
    """
    psutil.cpu_percent(interval=None, percpu=True)


def read_system_sample() -> SystemSample:
    """Collect one system reading. Call prime_cpu_counters() once before this."""
    # interval=None compares with the previous call, so this never blocks.
    per_core = psutil.cpu_percent(interval=None, percpu=True)
    memory = psutil.virtual_memory()

    try:
        disk = psutil.disk_usage(get_disk_path())
    except OSError:
        disk = None

    # Returns None on some virtual machines, or raises where unsupported.
    try:
        disk_io = psutil.disk_io_counters()
    except (OSError, RuntimeError, NotImplementedError):
        disk_io = None

    return SystemSample(
        # Overall CPU usage is the average of all logical cores.
        cpu_percent=round(sum(per_core) / len(per_core), 1) if per_core else 0.0,
        cpu_per_core=per_core,
        ram_percent=memory.percent,
        # total - available also counts memory the OS cannot easily give back,
        # and it always agrees with ram_percent.
        ram_used=memory.total - memory.available,
        ram_available=memory.available,
        ram_total=memory.total,
        disk_percent=disk.percent if disk else None,
        disk_used=disk.used if disk else None,
        disk_total=disk.total if disk else None,
        disk_read_bytes=disk_io.read_bytes if disk_io else None,
        disk_write_bytes=disk_io.write_bytes if disk_io else None,
    )


def get_cpu_info() -> dict:
    """Return core counts and clock speed. Some values can be None."""
    try:
        frequency = psutil.cpu_freq()
    except (OSError, RuntimeError, NotImplementedError, AttributeError):
        frequency = None  # Not available on some VMs and Apple Silicon Macs.
    return {
        "physical_cores": psutil.cpu_count(logical=False),
        "logical_cores": psutil.cpu_count(logical=True),
        "frequency_mhz": frequency.current if frequency and frequency.current else None,
    }


def get_uptime_seconds() -> float:
    """Seconds since the computer was started."""
    return max(0.0, time.time() - psutil.boot_time())


def get_os_name() -> str:
    return f"{platform.system()} {platform.release()}"
