import os
import subprocess
import sys

import psutil
import pytest

from modules import system_monitor
from modules.process_monitor import PROCESS_COLUMNS, ProcessMonitor, top_processes


def test_system_sample_agrees_with_psutil():
    system_monitor.prime_cpu_counters()
    sample = system_monitor.read_system_sample()
    memory = psutil.virtual_memory()
    assert sample.ram_total == memory.total
    assert sample.ram_percent == pytest.approx(memory.percent, abs=3)
    assert sample.ram_used + sample.ram_available == sample.ram_total
    assert 0 <= sample.cpu_percent <= 100
    assert len(sample.cpu_per_core) == psutil.cpu_count()


@pytest.mark.skipif(not os.path.exists("/proc/meminfo"), reason="Linux only")
def test_ram_agrees_with_linux_kernel():
    """Compare with the source itself instead of with psutil."""
    with open("/proc/meminfo") as file:
        values = {line.split(":")[0]: int(line.split()[1]) * 1024 for line in file}
    sample = system_monitor.read_system_sample()
    assert sample.ram_total == values["MemTotal"]
    assert sample.ram_available == pytest.approx(values["MemAvailable"], rel=0.05)


def test_unsupported_disk_statistics_do_not_crash(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("not supported")

    monkeypatch.setattr(psutil, "disk_usage", fail)
    monkeypatch.setattr(psutil, "disk_io_counters", lambda: None)
    sample = system_monitor.read_system_sample()
    assert sample.disk_percent is None
    assert sample.disk_read_bytes is None


def test_process_table_contains_this_process():
    table = ProcessMonitor().read()
    assert list(table.columns) == PROCESS_COLUMNS
    row = table[table["PID"] == os.getpid()].iloc[0]
    assert row["Memory (MB)"] > 1


def test_busy_process_is_measured():
    """A process that keeps one core busy should use about 100% / cores."""
    busy = subprocess.Popen([sys.executable, "-c", "while True: pass"])
    try:
        table = ProcessMonitor().read()
        cpu = table[table["PID"] == busy.pid].iloc[0]["CPU %"]
        expected = 100 / psutil.cpu_count()
        assert expected * 0.4 < cpu <= expected * 1.3
        assert busy.pid in top_processes(table, "CPU %", 5)["PID"].values
    finally:
        busy.kill()
        busy.wait()


def test_denied_and_ended_processes_are_handled(monkeypatch):
    class Denied:  # psutil fills in None when access is denied.
        info = {"pid": 5, "name": None, "cpu_percent": None, "memory_info": None,
                "memory_percent": None, "status": None}

    class Ended:
        @property
        def info(self):
            raise psutil.NoSuchProcess(6)

    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [Denied(), Ended()])
    table = ProcessMonitor().read()
    assert list(table["PID"]) == [5]
    assert table.iloc[0]["Name"] == "(access denied)"
