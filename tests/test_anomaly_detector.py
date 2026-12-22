from datetime import datetime, timedelta

import pytest

from config import BYTES_PER_MB, MonitorSettings
from modules.anomaly_detector import (
    ANOMALY,
    CRITICAL,
    THRESHOLD,
    WARNING,
    AnomalyDetector,
    find_spikes,
    rolling_baseline,
)

MB = BYTES_PER_MB
START = datetime(2026, 1, 1, 12, 0, 0)


def run(detector, settings=None, second=0, **values):
    sample = {"cpu_percent": 10, "ram_percent": 10, "disk_percent": 10,
              "download": 0.1 * MB, "upload": 0.1 * MB, **values}
    detector.check_sample(
        START + timedelta(seconds=second), settings=settings or MonitorSettings(), **sample
    )


@pytest.mark.parametrize(
    "field, limit, rule",
    [("cpu_percent", 80, "cpu_threshold"), ("ram_percent", 85, "ram_threshold"),
     ("disk_percent", 90, "disk_threshold"), ("download", 10 * MB, "download_threshold"),
     ("upload", 10 * MB, "upload_threshold")],
)
def test_threshold_warning_only_above_limit(field, limit, rule):
    detector = AnomalyDetector()
    run(detector, **{field: limit})
    assert not detector.alerts
    run(detector, **{field: limit + 1})
    alert = detector.alerts[0]
    assert (alert.rule, alert.category, alert.severity) == (rule, THRESHOLD, WARNING)


def test_lower_threshold_triggers_alert():
    detector = AnomalyDetector()
    run(detector, MonitorSettings(cpu_threshold=5), cpu_percent=10)
    assert detector.alerts[0].rule == "cpu_threshold"


def test_one_alert_per_problem_with_start_peak_and_end():
    detector = AnomalyDetector()
    for second, cpu in enumerate([85, 97, 90]):
        run(detector, second=second, cpu_percent=cpu)
    assert len(detector.alerts) == 1
    assert detector.alerts[0].is_active
    run(detector, second=3, cpu_percent=20)
    alert = detector.alerts[0]
    assert alert.started_at == START
    assert alert.ended_at == START + timedelta(seconds=3)
    assert alert.peak_value == 97


def test_traffic_spike_is_a_measured_anomaly():
    detector = AnomalyDetector()
    for second in range(10):
        run(detector, second=second)
    assert not detector.alerts
    run(detector, second=10, download=2 * MB)  # 20 times the average
    assert [alert.category for alert in detector.alerts] == [ANOMALY]
    assert detector.alerts[0].started_at == START + timedelta(seconds=10)


def test_no_spike_before_baseline_is_ready():
    detector = AnomalyDetector()
    for _ in range(9):
        run(detector)
    run(detector, download=5 * MB)
    assert not detector.alerts


def test_tiny_increase_is_not_a_spike():
    values = [1024.0] * 10 + [10 * 1024.0]  # 1 KB/s -> 10 KB/s
    assert not any(find_spikes(values, MonitorSettings()))


def test_find_spikes_marks_only_the_spike():
    values = [None] + [0.2 * MB] * 10 + [3 * MB, 0.2 * MB]
    assert [i for i, flag in enumerate(find_spikes(values, MonitorSettings())) if flag] == [11]


def test_rolling_baseline():
    assert rolling_baseline([10, None, 20], 2) == 15
    assert rolling_baseline([10, None], 2) is None


def test_connectivity_failure_is_critical_and_recovers():
    detector = AnomalyDetector()
    detector.check_connectivity(START, online=False)
    assert detector.alerts[0].severity == CRITICAL
    assert detector.alerts[0].is_active
    detector.check_connectivity(START + timedelta(seconds=15), online=True)
    assert not detector.alerts[0].is_active


def test_missing_values_do_not_crash():
    detector = AnomalyDetector()
    run(detector, cpu_percent=None, ram_percent=None, disk_percent=None,
        download=None, upload=None)
    assert not detector.alerts
