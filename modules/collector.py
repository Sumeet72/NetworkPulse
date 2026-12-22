"""
Background collection: the heart of NetworkPulse.

Streamlit runs the page script again after every click and every refresh. If
the pages took the measurements themselves, monitoring would stop whenever no
page was open, and two browser tabs would disturb each other's calculations.

Instead ONE collector takes the measurements in background threads, and the
pages only read its results:

    sampler thread       every refresh interval  -> CPU, RAM, disk, network
    connectivity thread  every 15 seconds        -> online / offline

The connectivity check has its own thread because it can wait several seconds
for an answer while offline, which would delay the other measurements.
"""

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

from config import (
    CONNECTIVITY_INTERVAL_SECONDS,
    MEMORY_HISTORY_SAMPLES,
    RETENTION_DAYS,
    MonitorSettings,
)
from modules.anomaly_detector import Alert, AnomalyDetector
from modules.connectivity import check_internet
from modules.network_monitor import (
    ALL_INTERFACES,
    TrafficCounters,
    TrafficSpeed,
    calculate_speeds,
    read_traffic_counters,
)
from modules.system_monitor import SystemSample, prime_cpu_counters, read_system_sample
from utils.data_storage import HistoryStore
from utils.helpers import calculate_rate

logger = logging.getLogger(__name__)


@dataclass
class Sample:
    """Everything measured at one moment."""

    timestamp: datetime
    system: SystemSample
    counters: dict[str, TrafficCounters]
    speeds: dict[str, TrafficSpeed]
    disk_read_speed: float | None
    disk_write_speed: float | None


class MonitoringCollector:
    def __init__(self, store: HistoryStore, settings: MonitorSettings | None = None) -> None:
        self.store = store
        self.settings = settings or MonitorSettings()
        self.online: bool | None = None  # None = not checked yet
        self.last_online_check: datetime | None = None
        self.last_error: str | None = None

        self._history: deque[Sample] = deque(maxlen=MEMORY_HISTORY_SAMPLES)
        self._detector = AnomalyDetector()
        self._previous: Sample | None = None
        self._previous_time = 0.0
        # Threads share the history and alerts. The lock makes sure nobody
        # reads them at the exact moment they are being changed.
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    # ------------------------------------------------------------ Control ---
    def start(self) -> None:
        if self._threads:
            return
        # daemon=True lets Python exit without waiting for these threads.
        self._threads = [
            threading.Thread(target=self._sample_loop, name="sampler", daemon=True),
            threading.Thread(target=self._connectivity_loop, name="connectivity", daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=10)
        self._threads = []

    # --------------------------------------------------------- Collection ---
    def collect_once(self) -> Sample:
        """Take one sample, check the alert rules and save it."""
        now = time.monotonic()  # Not affected if the clock is changed.
        elapsed = now - self._previous_time
        system = read_system_sample()
        counters = read_traffic_counters()
        previous = self._previous

        def disk_rate(field: str) -> float | None:
            if previous is None:
                return None
            return calculate_rate(
                getattr(system, field), getattr(previous.system, field), elapsed
            )

        sample = Sample(
            timestamp=datetime.now(),
            system=system,
            counters=counters,
            speeds=calculate_speeds(counters, previous.counters if previous else {}, elapsed),
            disk_read_speed=disk_rate("disk_read_bytes"),
            disk_write_speed=disk_rate("disk_write_bytes"),
        )
        self._previous, self._previous_time = sample, now

        speed = sample.speeds.get(ALL_INTERFACES, TrafficSpeed())
        with self._lock:
            self._history.append(sample)
            self._detector.check_sample(
                sample.timestamp,
                system.cpu_percent,
                system.ram_percent,
                system.disk_percent,
                speed.download,
                speed.upload,
                self.settings,
            )
        self.store.append(self._to_csv_row(sample))
        return sample

    def check_connection(self) -> None:
        online = check_internet()
        with self._lock:
            self.online = online
            self.last_online_check = datetime.now()
            self._detector.check_connectivity(self.last_online_check, online)

    def _sample_loop(self) -> None:
        self.store.remove_old_rows(RETENTION_DAYS)
        # psutil remembers the last CPU reading separately for every thread,
        # so this must run in the same thread that takes the samples.
        prime_cpu_counters()
        self._stop.wait(0.5)
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                self.collect_once()
                self.last_error = None
            except Exception as error:  # Monitoring must survive one bad reading.
                logger.exception("Could not take a sample")
                self.last_error = f"{type(error).__name__}: {error}"
            # Short waits let a changed refresh interval take effect at once.
            while time.monotonic() - started < self.settings.refresh_seconds:
                if self._stop.wait(0.25):
                    return

    def _connectivity_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.check_connection()
            except Exception:
                logger.exception("Connectivity check failed")
            self._stop.wait(CONNECTIVITY_INTERVAL_SECONDS)

    @staticmethod
    def _to_csv_row(sample: Sample) -> dict:
        speed = sample.speeds.get(ALL_INTERFACES, TrafficSpeed())
        total = sample.counters.get(ALL_INTERFACES)

        def rounded(value: float | None) -> float | None:
            return None if value is None else round(value, 1)

        return {
            "timestamp": sample.timestamp.isoformat(timespec="milliseconds"),
            "cpu_percent": sample.system.cpu_percent,
            "ram_percent": sample.system.ram_percent,
            "disk_percent": sample.system.disk_percent,
            "upload_speed_bps": rounded(speed.upload),
            "download_speed_bps": rounded(speed.download),
            "bytes_sent": total.bytes_sent if total else None,
            "bytes_received": total.bytes_received if total else None,
        }

    # ------------------------------------------------ Used by the dashboard ---
    def latest(self) -> Sample | None:
        with self._lock:
            return self._history[-1] if self._history else None

    def sample_count(self) -> int:
        with self._lock:
            return len(self._history)

    def recent_alerts(self) -> list[Alert]:
        """All logged alerts, newest first."""
        with self._lock:
            return list(reversed(self._detector.alerts))

    def active_alerts(self) -> list[Alert]:
        return [alert for alert in self.recent_alerts() if alert.is_active]

    def history_table(self, minutes: int, interface: str = ALL_INTERFACES) -> pd.DataFrame:
        """Recent samples as a table, ready for charts."""
        since = datetime.now() - timedelta(minutes=minutes)
        with self._lock:
            samples = [sample for sample in self._history if sample.timestamp >= since]
        rows = []
        for sample in samples:
            speed = sample.speeds.get(interface, TrafficSpeed())
            rows.append(
                {
                    "timestamp": sample.timestamp,
                    "cpu": sample.system.cpu_percent,
                    "ram": sample.system.ram_percent,
                    "disk_read": sample.disk_read_speed,
                    "disk_write": sample.disk_write_speed,
                    "download": speed.download,
                    "upload": speed.upload,
                }
            )
        columns = ["timestamp", "cpu", "ram", "disk_read", "disk_write", "download", "upload"]
        table = pd.DataFrame(rows, columns=columns)
        for column in columns[1:]:
            table[column] = pd.to_numeric(table[column])
        return table
