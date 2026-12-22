"""Page 1: the most important numbers on one screen."""

import streamlit as st

from modules.network_monitor import ALL_INTERFACES, TrafficCounters, TrafficSpeed
from utils.helpers import format_bytes, format_megabits, format_percent, format_speed
from views.shared import (
    BLUE,
    ORANGE,
    TEAL,
    VIOLET,
    get_collector,
    line_chart,
    live,
    metric_row,
    page_header,
    show_alert,
    show_waiting_message,
    speed_unit,
)


def render() -> None:
    page_header("Overview", "Live status of this computer and its network connection.")
    live(_live_section)


def _show_connection_status() -> None:
    collector = get_collector()
    if collector.online is None:
        st.badge("Checking connection", icon=":material/hourglass_empty:", color="gray")
        return
    checked = f"checked at {collector.last_online_check:%H:%M:%S}"
    if collector.online:
        st.badge(f"Online, {checked}", icon=":material/check_circle:", color="green")
    else:
        st.badge(f"Offline, {checked}", icon=":material/error:", color="red")


def _live_section() -> None:
    collector = get_collector()
    _show_connection_status()

    sample = collector.latest()
    if sample is None:
        show_waiting_message()
        return
    for alert in collector.active_alerts():
        show_alert(alert)

    system = sample.system
    total = sample.counters.get(ALL_INTERFACES)
    speed = sample.speeds.get(ALL_INTERFACES, TrafficSpeed())
    metric_row(
        [
            ("CPU usage", format_percent(system.cpu_percent), "Average of all cores"),
            ("RAM usage", format_percent(system.ram_percent), None),
            ("Available memory", format_bytes(system.ram_available), None),
            ("Disk usage", format_percent(system.disk_percent), "System drive"),
        ]
    )
    if total is None:
        st.info("No network interface was found on this computer.", icon=":material/lan:")
    counters = total or TrafficCounters()
    metric_row(
        [
            ("Download speed", format_speed(speed.download), format_megabits(speed.download)),
            ("Upload speed", format_speed(speed.upload), format_megabits(speed.upload)),
            (
                "Total received",
                format_bytes(counters.bytes_received if total else None),
                "Since the operating system started counting, usually at boot",
            ),
            (
                "Total sent",
                format_bytes(counters.bytes_sent if total else None),
                "Since the operating system started counting, usually at boot",
            ),
        ]
    )

    history = collector.history_table(minutes=5)
    left, right = st.columns(2)
    with left:
        st.subheader("CPU and RAM, last 5 minutes")
        line_chart(
            history,
            [("cpu", "CPU", TEAL), ("ram", "RAM", VIOLET)],
            unit="%",
            key="overview_system",
            percent=True,
        )
    with right:
        st.subheader("Network speed, last 5 minutes")
        scale, unit = speed_unit(history, ["download", "upload"])
        line_chart(
            history,
            [("download", "Download", BLUE), ("upload", "Upload", ORANGE)],
            unit=unit,
            key="overview_network",
            scale=scale,
        )
