"""
Rule-based alerts. No machine learning is used.

There are three kinds of alert, and they are always labelled:

  Threshold    a value is above a fixed limit chosen by the user
  Anomaly      traffic is far above its own recent average (rolling baseline)
  Connectivity the internet check failed
"""

from collections import deque
from dataclasses import dataclass
from datetime import datetime

from config import BYTES_PER_MB, MAX_ALERTS_KEPT, MonitorSettings
from utils.helpers import format_percent, format_speed

WARNING = "Warning"
CRITICAL = "Critical"

THRESHOLD = "Threshold"
ANOMALY = "Anomaly"
CONNECTIVITY = "Connectivity"


@dataclass
class Alert:
    """One alert, from the moment the problem starts until it ends."""

    rule: str
    category: str
    severity: str
    title: str
    message: str
    started_at: datetime
    ended_at: datetime | None = None
    peak_value: float | None = None

    @property
    def is_active(self) -> bool:
        return self.ended_at is None


def rolling_baseline(recent_values: list[float | None], min_samples: int) -> float | None:
    """Average of the recent values, or None if there are not enough yet."""
    measured = [value for value in recent_values if value is not None]
    if len(measured) < max(1, min_samples):
        return None
    return sum(measured) / len(measured)


def is_spike(
    current: float | None, baseline: float | None, multiplier: float, minimum: float
) -> bool:
    """
    A spike must pass both tests:
      1. it is at least `multiplier` times the recent average, and
      2. it is at least `minimum` bytes per second.
    Without test 2, going from 1 KB/s to 5 KB/s would count as a spike.
    """
    if current is None or baseline is None:
        return False
    return current >= minimum and current >= baseline * multiplier


def find_spikes(values: list[float | None], settings: MonitorSettings) -> list[bool]:
    """Mark each value that was a spike compared with the samples before it."""
    window = settings.baseline_samples
    flags = []
    for index, value in enumerate(values):
        baseline = rolling_baseline(
            values[max(0, index - window) : index], settings.baseline_min_samples
        )
        flags.append(
            is_spike(
                value, baseline, settings.spike_multiplier, settings.spike_min_mb * BYTES_PER_MB
            )
        )
    return flags


class AnomalyDetector:
    """Checks every new sample and keeps a log of alerts."""

    def __init__(self) -> None:
        self.alerts: deque[Alert] = deque(maxlen=MAX_ALERTS_KEPT)
        self._active: dict[str, Alert] = {}
        self._recent = {"Download": deque(), "Upload": deque()}

    def check_sample(
        self,
        timestamp: datetime,
        cpu_percent: float | None,
        ram_percent: float | None,
        disk_percent: float | None,
        download: float | None,
        upload: float | None,
        settings: MonitorSettings,
    ) -> None:
        """Compare one sample with every rule."""
        for name, value, limit in [
            ("CPU", cpu_percent, settings.cpu_threshold),
            ("RAM", ram_percent, settings.ram_threshold),
            ("Disk", disk_percent, settings.disk_threshold),
        ]:
            self._update(
                rule=f"{name.lower()}_threshold",
                problem=value is not None and value > limit,
                timestamp=timestamp,
                category=THRESHOLD,
                severity=WARNING,
                title=f"High {name} usage",
                message=f"{name} usage is {format_percent(value)} (your limit is {limit:g}%).",
                value=value,
            )
        for direction, speed in [("Download", download), ("Upload", upload)]:
            self._check_traffic(timestamp, direction, speed, settings)

    def check_connectivity(self, timestamp: datetime, online: bool) -> None:
        self._update(
            rule="connectivity",
            problem=not online,
            timestamp=timestamp,
            category=CONNECTIVITY,
            severity=CRITICAL,
            title="No internet connection",
            message="None of the connectivity targets could be reached.",
            value=None,
        )

    def _check_traffic(
        self,
        timestamp: datetime,
        direction: str,
        speed: float | None,
        settings: MonitorSettings,
    ) -> None:
        # Rule 1: fixed limit.
        limit = settings.traffic_threshold_mb * BYTES_PER_MB
        self._update(
            rule=f"{direction.lower()}_threshold",
            problem=speed is not None and speed > limit,
            timestamp=timestamp,
            category=THRESHOLD,
            severity=WARNING,
            title=f"High {direction.lower()} traffic",
            message=f"{direction} speed is {format_speed(speed)} "
            f"(your limit is {format_speed(limit)}).",
            value=speed,
        )

        # Rule 2: compare with the recent average. The current value is added
        # to the baseline afterwards, so a spike is never compared with itself.
        recent = self._recent[direction]
        while len(recent) > settings.baseline_samples:
            recent.popleft()
        baseline = rolling_baseline(list(recent), settings.baseline_min_samples)
        self._update(
            rule=f"{direction.lower()}_spike",
            problem=is_spike(
                speed, baseline, settings.spike_multiplier, settings.spike_min_mb * BYTES_PER_MB
            ),
            timestamp=timestamp,
            category=ANOMALY,
            severity=WARNING,
            title=f"Sudden {direction.lower()} increase",
            message=f"{direction} speed jumped to {format_speed(speed)}. "
            f"The recent average was {format_speed(baseline)}.",
            value=speed,
        )
        if speed is not None:
            recent.append(speed)

    def _update(
        self,
        rule: str,
        problem: bool,
        timestamp: datetime,
        category: str,
        severity: str,
        title: str,
        message: str,
        value: float | None,
    ) -> None:
        """
        Open an alert when a problem starts and close it when it ends.

        This gives one log entry per problem. Without it, 10 minutes of high
        CPU would create hundreds of identical alerts.
        """
        active = self._active.get(rule)
        if problem and active is None:
            alert = Alert(
                rule, category, severity, title, message, timestamp, peak_value=value
            )
            self._active[rule] = alert
            self.alerts.append(alert)
        elif problem and value is not None and value > (active.peak_value or 0):
            active.peak_value = value
            active.message = message
        elif not problem and active is not None:
            active.ended_at = timestamp
            del self._active[rule]
