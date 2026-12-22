"""Lists running processes with their CPU and memory use. Read-only."""

import threading
import time

import pandas as pd
import psutil

PROCESS_COLUMNS = ["PID", "Name", "CPU %", "Memory %", "Memory (MB)", "Status"]


class ProcessMonitor:
    """
    Reads the process list.

    psutil measures a process's CPU use between two calls, so the object is
    kept alive between dashboard refreshes instead of being created each time.
    """

    # Readings closer together than this are too short to measure CPU reliably.
    MIN_INTERVAL_SECONDS = 1.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_read = 0.0
        self._last_table = pd.DataFrame(columns=PROCESS_COLUMNS)

    def read(self) -> pd.DataFrame:
        """Return one row per process."""
        with self._lock:
            age = time.monotonic() - self._last_read
            if self._last_read and age < self.MIN_INTERVAL_SECONDS:
                return self._last_table.copy()
            if not self._last_read or age > 60:
                # First reading, or the last one is too old: measure a fresh
                # half-second window so the numbers describe "now".
                self._collect()
                time.sleep(0.5)
            self._last_table = self._collect()
            self._last_read = time.monotonic()
            return self._last_table.copy()

    @staticmethod
    def _collect() -> pd.DataFrame:
        logical_cores = psutil.cpu_count(logical=True) or 1
        rows = []
        # process_iter() itself skips processes that end during the loop. With
        # attrs=[...] a value we are not allowed to read becomes None.
        attributes = ["pid", "name", "cpu_percent", "memory_info", "memory_percent", "status"]
        for process in psutil.process_iter(attributes):
            try:
                info = process.info
                if info["pid"] == 0:
                    continue  # Windows "System Idle Process" is unused CPU time.
                memory = info["memory_info"]
                cpu = info["cpu_percent"]
                rows.append(
                    {
                        "PID": info["pid"],
                        "Name": info["name"] or "(access denied)",
                        # psutil gives 100% per core. Dividing by the number of
                        # cores matches Windows Task Manager (0-100% overall).
                        "CPU %": None if cpu is None else round(cpu / logical_cores, 1),
                        "Memory %": info["memory_percent"],
                        "Memory (MB)": memory.rss / 1024**2 if memory else None,
                        "Status": info["status"] or "unknown",
                    }
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        table = pd.DataFrame(rows, columns=PROCESS_COLUMNS)
        for column in ["CPU %", "Memory %", "Memory (MB)"]:
            table[column] = pd.to_numeric(table[column])
        return table


def top_processes(table: pd.DataFrame, sort_by: str, limit: int) -> pd.DataFrame:
    """Return the processes with the highest value in one column."""
    return table.sort_values(sort_by, ascending=False, na_position="last").head(limit)
