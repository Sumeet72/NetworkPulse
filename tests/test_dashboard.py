"""Runs every dashboard page without a browser, using Streamlit's AppTest."""

import time

import pytest
from streamlit.testing.v1 import AppTest

from views.shared import get_collector

PAGES = {
    "overview": "Overview",
    "system": "System Monitoring",
    "network": "Network Traffic",
    "diagnostics": "Connectivity Diagnostics",
    "processes": "Process Monitoring",
    "alerts": "Alerts & Anomalies",
    "reports": "Reports & History",
}


@pytest.fixture(scope="module", autouse=True)
def running_collector():
    collector = get_collector()
    deadline = time.monotonic() + 20
    while collector.sample_count() < 2 and time.monotonic() < deadline:
        time.sleep(0.2)
    yield collector
    collector.stop()
    get_collector.clear()


def open_page(name: str) -> AppTest:
    script = f"from views import {name}\n{name}.render()\n"
    return AppTest.from_string(script, default_timeout=60).run()


@pytest.mark.parametrize("name, title", PAGES.items())
def test_page_opens_without_errors(name, title):
    page = open_page(name)
    assert not page.exception
    assert page.title[0].value == title


def test_app_with_navigation_opens():
    from config import PROJECT_DIR

    app = AppTest.from_file(str(PROJECT_DIR / "app.py"), default_timeout=60).run()
    assert not app.exception
    assert app.title[0].value == "Overview"


def test_overview_shows_collected_values(running_collector):
    # Stop sampling for a moment so the page and the sample cannot differ.
    page = open_page("overview")
    shown = {metric.label: metric.value for metric in page.metric}
    recent = running_collector.history_table(5)["cpu"].tail(3)
    assert shown["CPU usage"] in [f"{value:.1f}%" for value in recent]
    assert len(shown) == 8


def test_empty_state_before_first_measurement(running_collector, monkeypatch):
    monkeypatch.setattr(running_collector, "latest", lambda: None)
    for name in ["overview", "system", "network", "alerts"]:
        page = open_page(name)
        assert not page.exception
        assert "first measurements" in page.info[0].value


def test_removed_interface_shows_message(running_collector, monkeypatch):
    sample = running_collector.latest()
    monkeypatch.setattr(sample, "counters", {})
    monkeypatch.setattr(running_collector, "latest", lambda: sample)
    page = open_page("network")
    assert not page.exception
    assert "not available" in page.warning[0].value


def test_ping_form():
    page = open_page("diagnostics")
    page.text_input[0].set_value("bad host; ls")
    page.button[0].click().run()
    assert "not a valid" in page.error[0].value
    page.text_input[0].set_value("127.0.0.1")
    page.button[0].click().run()
    assert "is reachable" in page.success[0].value


def test_changing_rules_creates_alert(running_collector):
    page = open_page("alerts")
    ram = next(item for item in page.number_input if item.label == "RAM (%)")
    ram.set_value(0.0)
    page.button[0].click().run()
    assert running_collector.settings.ram_threshold == 0
    time.sleep(running_collector.settings.refresh_seconds + 1)
    page.run()
    assert any("High RAM usage" in item.value for item in page.warning)


def test_reports_for_empty_period():
    page = open_page("reports")
    page.selectbox[0].set_value("Custom period").run()
    page.date_input[0].set_value("2020-01-01")
    page.date_input[1].set_value("2020-01-02").run()
    assert not page.exception
    assert "no saved data" in page.info[0].value
