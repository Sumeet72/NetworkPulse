"""Page 6: active alerts, the alert log and the alert rules."""

import pandas as pd
import streamlit as st

from modules.anomaly_detector import ANOMALY, CONNECTIVITY, THRESHOLD, Alert
from utils.helpers import format_percent, format_speed
from views.shared import (
    get_collector,
    live,
    metric_row,
    page_header,
    show_alert,
    show_waiting_message,
)

SECTIONS = [
    (
        ANOMALY,
        "Measured anomalies",
        "Traffic that was far above its own recent average. The baseline is calculated "
        "from measurements, so it adapts to this computer.",
    ),
    (
        THRESHOLD,
        "Threshold warnings",
        "A value went above a fixed limit that you set. This is not proof of a problem.",
    ),
    (CONNECTIVITY, "Connectivity alerts", "The internet connection check failed."),
]


def render() -> None:
    page_header(
        "Alerts & Anomalies",
        "Rule-based checks on every sample. No machine learning is involved.",
    )
    _show_settings_form()
    live(_live_section)


def _show_settings_form() -> None:
    settings = get_collector().settings
    with st.expander("Alert rules", icon=":material/tune:"), st.form("rules", border=False):
        st.markdown("**Fixed limits (threshold warnings)**")
        first, second, third, fourth = st.columns(4)
        cpu = first.number_input("CPU (%)", 0.0, 100.0, settings.cpu_threshold, 5.0)
        ram = second.number_input("RAM (%)", 0.0, 100.0, settings.ram_threshold, 5.0)
        disk = third.number_input("Disk (%)", 0.0, 100.0, settings.disk_threshold, 5.0)
        traffic = fourth.number_input(
            "Traffic (MB/s)", 0.001, 10000.0, settings.traffic_threshold_mb, 1.0, format="%.3f"
        )
        st.markdown("**Rolling baseline (measured anomalies)**")
        first, second, third = st.columns(3)
        multiplier = first.number_input(
            "Times the recent average", 1.1, 100.0, settings.spike_multiplier, 0.5
        )
        minimum = second.number_input(
            "Ignore below (MB/s)", 0.001, 1000.0, settings.spike_min_mb, 0.1, format="%.3f"
        )
        samples = third.number_input(
            "Samples in the average", settings.baseline_min_samples, 300, settings.baseline_samples
        )
        if st.form_submit_button("Apply rules", type="primary"):
            settings.cpu_threshold = cpu
            settings.ram_threshold = ram
            settings.disk_threshold = disk
            settings.traffic_threshold_mb = traffic
            settings.spike_multiplier = multiplier
            settings.spike_min_mb = minimum
            settings.baseline_samples = int(samples)
            st.success("Rules updated. They apply from the next sample.")
        st.caption("Changes last until the app is restarted. Defaults are in config.py.")


def _peak_text(alert: Alert) -> str:
    if alert.peak_value is None:
        return "-"
    is_traffic = alert.rule.startswith(("download", "upload"))
    return (format_speed if is_traffic else format_percent)(alert.peak_value)


def alerts_to_table(alerts: list[Alert]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Started": alert.started_at.strftime("%Y-%m-%d %H:%M:%S"),
                "Ended": alert.ended_at.strftime("%H:%M:%S") if alert.ended_at else "Active",
                "Severity": alert.severity,
                "Type": alert.category,
                "Alert": alert.title,
                "Peak": _peak_text(alert),
                "Details": alert.message,
            }
            for alert in alerts
        ]
    )


def _live_section() -> None:
    collector = get_collector()
    if collector.latest() is None:
        show_waiting_message()
        return
    alerts = collector.recent_alerts()
    active = [alert for alert in alerts if alert.is_active]

    metric_row(
        [("Active alerts", str(len(active)), None)]
        + [
            (title, str(sum(alert.category == category for alert in alerts)), "Since app start")
            for category, title, _ in SECTIONS
        ]
    )
    needed = collector.settings.baseline_min_samples
    # The very first sample has no speed yet, so one extra sample is needed.
    ready = collector.sample_count() - 1
    if ready < needed:
        st.info(
            f"Learning the normal traffic level: {max(ready, 0)} of {needed} samples collected.",
            icon=":material/hourglass_empty:",
        )

    st.subheader("Active now")
    if not active:
        st.success("No active alerts.", icon=":material/check_circle:")
    for alert in active:
        show_alert(alert)

    for category, title, explanation in SECTIONS:
        st.subheader(title)
        st.caption(explanation)
        matching = [alert for alert in alerts if alert.category == category]
        if matching:
            st.dataframe(
                alerts_to_table(matching).drop(columns="Type"),
                hide_index=True, width="stretch", key=f"alerts_{category}",
            )
        else:
            st.markdown("None since the app started.")

    if alerts:
        st.download_button(
            "Download alert log (CSV)",
            alerts_to_table(alerts).to_csv(index=False).encode("utf-8"),
            "networkpulse_alerts.csv",
            "text/csv",
            icon=":material/download:",
        )
