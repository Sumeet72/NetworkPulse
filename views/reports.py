"""Page 7: stored history, filters and downloads."""

from datetime import datetime, time, timedelta

import streamlit as st

from config import RETENTION_DAYS
from modules.connectivity import get_hostname
from modules.report_generator import (
    build_summary,
    history_to_csv,
    prepare_for_chart,
    summary_to_text,
)
from utils.helpers import format_bytes, format_duration, format_percent, format_speed
from views.shared import (
    BLUE,
    ORANGE,
    TEAL,
    VIOLET,
    get_collector,
    line_chart,
    metric_row,
    page_header,
    speed_unit,
)

PERIODS = {
    "Last 15 minutes": timedelta(minutes=15),
    "Last hour": timedelta(hours=1),
    "Last 24 hours": timedelta(hours=24),
    "All stored data": None,
}
CUSTOM = "Custom period"
TABLE_ROWS = 500


def render() -> None:
    page_header(
        "Reports & History",
        f"Measurements saved on this computer. Data older than {RETENTION_DAYS} days is removed.",
    )
    start, end = _choose_period()
    if start and end and start > end:
        st.error("The start must be before the end.", icon=":material/error:")
        return

    store = get_collector().store
    history = store.load(start, end)
    if store.last_error:
        st.warning(store.last_error, icon=":material/warning:")
    summary = build_summary(history)
    if summary is None:
        st.info(
            "There is no saved data for this period. Choose a longer period, or let the app "
            "run for a minute and refresh.",
            icon=":material/database:",
        )
        return

    st.caption(
        f"{summary['samples']:,} samples from {summary['start']:%d %b %Y %H:%M:%S} "
        f"to {summary['end']:%d %b %Y %H:%M:%S}."
    )
    metric_row(
        [
            ("Average CPU", format_percent(summary["cpu_average"]),
             f"Peak {format_percent(summary['cpu_peak'])}"),
            ("Average RAM", format_percent(summary["ram_average"]),
             f"Peak {format_percent(summary['ram_peak'])}"),
            ("Disk usage", format_percent(summary["disk_latest"]), "Latest value"),
            ("Time monitored", format_duration(summary["monitored_seconds"]), None),
        ]
    )
    metric_row(
        [
            ("Data downloaded", format_bytes(summary["downloaded_bytes"]),
             "Only while NetworkPulse was running"),
            ("Data uploaded", format_bytes(summary["uploaded_bytes"]),
             "Only while NetworkPulse was running"),
            ("Peak download", format_speed(summary["download_peak"]), None),
            ("Peak upload", format_speed(summary["upload_peak"]), None),
        ]
    )

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    left, right = st.columns(2)
    left.download_button(
        "Export data (CSV)", history_to_csv(history), f"networkpulse_data_{stamp}.csv",
        "text/csv", icon=":material/download:", width="stretch",
    )
    right.download_button(
        "Download summary (TXT)", summary_to_text(summary, get_hostname()),
        f"networkpulse_summary_{stamp}.txt", "text/plain",
        icon=":material/description:", width="stretch",
    )

    chart_data = prepare_for_chart(history)
    st.subheader("CPU, RAM and disk usage")
    line_chart(
        chart_data,
        [
            ("cpu_percent", "CPU", TEAL),
            ("disk_percent", "Disk", ORANGE),
            ("ram_percent", "RAM", VIOLET),
        ],
        "%", "history_system", percent=True,
    )
    st.subheader("Network speed")
    columns = ["download_speed_bps", "upload_speed_bps"]
    scale, unit = speed_unit(chart_data, columns)
    line_chart(
        chart_data,
        [(columns[0], "Download", BLUE), (columns[1], "Upload", ORANGE)],
        unit, "history_network", scale=scale,
    )
    if len(chart_data) < len(history):
        st.caption("Long periods are drawn as averages, so short peaks can look lower.")

    with st.expander(f"Show data (newest {TABLE_ROWS} rows)"):
        st.dataframe(
            history.iloc[::-1].head(TABLE_ROWS), hide_index=True, width="stretch"
        )


def _choose_period() -> tuple[datetime | None, datetime | None]:
    left, right = st.columns([3, 1], vertical_alignment="bottom")
    choice = left.selectbox("Time period", [*PERIODS, CUSTOM], index=1)
    right.button("Refresh data", icon=":material/refresh:", width="stretch")

    if choice != CUSTOM:
        length = PERIODS[choice]
        return (datetime.now() - length if length else None), None

    today = datetime.now().date()
    columns = st.columns(4)
    start_day = columns[0].date_input("Start date", today)
    start_time = columns[1].time_input("Start time", time(0, 0))
    end_day = columns[2].date_input("End date", today)
    end_time = columns[3].time_input("End time", time(23, 59))
    # Include the whole of the chosen last minute.
    return (
        datetime.combine(start_day, start_time),
        datetime.combine(end_day, end_time) + timedelta(seconds=59.999),
    )
