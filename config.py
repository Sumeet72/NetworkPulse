"""
Central configuration for NetworkPulse.

Every default value lives here, so you never have to search through the code
to change a limit. Values inside MonitorSettings can also be changed while the
app is running, from the sidebar and the "Alerts & Anomalies" page.
"""

import os
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "NetworkPulse"
APP_TAGLINE = "Network monitoring, traffic analysis and anomaly detection"

# ---------------------------------------------------------------- Storage ---
PROJECT_DIR = Path(__file__).resolve().parent
# NETWORKPULSE_DATA_DIR lets the tests (or you) keep data somewhere else.
DATA_DIR = Path(os.environ.get("NETWORKPULSE_DATA_DIR", PROJECT_DIR / "data"))
HISTORY_FILE = DATA_DIR / "monitoring_history.csv"
RETENTION_DAYS = 7  # Older rows are removed each time the app starts.

# ------------------------------------------------------------- Collection ---
REFRESH_OPTIONS_SECONDS = [1, 2, 5, 10, 30]
MEMORY_HISTORY_SAMPLES = 1800  # 1 hour of live chart data at 2 s per sample.

# ----------------------------------------------------------- Connectivity ---
# The status check opens (and immediately closes) a TCP connection to these
# public DNS providers. One success is enough to call the machine "Online".
# They are IP addresses on purpose: the check still works if DNS is broken.
CONNECTIVITY_TARGETS = [("1.1.1.1", 443), ("8.8.8.8", 443), ("1.1.1.1", 53)]
CONNECTIVITY_INTERVAL_SECONDS = 15
CONNECTIVITY_TIMEOUT_SECONDS = 2.0

PING_TIMEOUT_SECONDS = 2
PING_MAX_COUNT = 10

# ----------------------------------------------------------------- Alerts ---
MAX_ALERTS_KEPT = 200
BYTES_PER_MB = 1024 * 1024


@dataclass
class MonitorSettings:
    """Settings the user can change while the app is running."""

    refresh_seconds: int = 2

    # Fixed limits (threshold warnings)
    cpu_threshold: float = 80.0  # percent
    ram_threshold: float = 85.0  # percent
    disk_threshold: float = 90.0  # percent
    traffic_threshold_mb: float = 10.0  # MB per second, per direction

    # Rolling baseline (measured anomalies)
    spike_multiplier: float = 3.0  # "3 times the recent average"
    spike_min_mb: float = 0.5  # ignore tiny spikes, e.g. 1 KB/s -> 5 KB/s
    baseline_samples: int = 30  # how many recent samples form the baseline
    baseline_min_samples: int = 10  # do not judge before this many exist
