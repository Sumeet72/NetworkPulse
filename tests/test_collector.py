import time

import pytest

from config import MonitorSettings
from modules import collector as collector_module
from modules.collector import MonitoringCollector
from modules.network_monitor import ALL_INTERFACES
from utils.data_storage import HistoryStore


@pytest.fixture
def collector(tmp_path):
    item = MonitoringCollector(HistoryStore(tmp_path / "h.csv"), MonitorSettings(refresh_seconds=1))
    yield item
    item.stop()


def test_samples_reach_memory_and_csv(collector):
    collector.collect_once()
    time.sleep(0.2)
    collector.collect_once()
    assert collector.sample_count() == 2
    table = collector.history_table(minutes=5)
    stored = collector.store.load()
    assert list(stored["cpu_percent"]) == list(table["cpu"])
    assert stored["download_speed_bps"].isna().iloc[0]  # First speed is unknown, not 0.


def test_unknown_interface_gives_empty_speeds(collector):
    collector.collect_once()
    assert collector.history_table(5, "unplugged0")["download"].isna().all()


def test_no_network_interfaces(collector, monkeypatch):
    monkeypatch.setattr(collector_module, "read_traffic_counters", lambda: {})
    collector.collect_once()
    sample = collector.collect_once()
    assert ALL_INTERFACES not in sample.counters
    assert len(collector.store.load()) == 2


def test_offline_creates_critical_alert(collector, monkeypatch):
    monkeypatch.setattr(collector_module, "check_internet", lambda: False)
    collector.check_connection()
    assert collector.online is False
    assert collector.active_alerts()[0].severity == "Critical"
    monkeypatch.setattr(collector_module, "check_internet", lambda: True)
    collector.check_connection()
    assert collector.active_alerts() == []


def test_background_threads_survive_errors(collector, monkeypatch):
    monkeypatch.setattr(collector_module, "check_internet", lambda: True)
    working = collector_module.read_system_sample
    calls = []

    def fails_once():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("temporary problem")
        return working()

    monkeypatch.setattr(collector_module, "read_system_sample", fails_once)
    collector.start()
    deadline = time.monotonic() + 10
    while collector.sample_count() < 2 and time.monotonic() < deadline:
        time.sleep(0.1)
    assert collector.sample_count() >= 2
    assert collector.last_error is None
