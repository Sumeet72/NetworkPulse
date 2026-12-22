"""Page 2: CPU, memory, disk and uptime."""

import pandas as pd
import streamlit as st

from modules.system_monitor import get_cpu_info, get_os_name, get_uptime_seconds
from utils.helpers import format_bytes, format_duration, format_percent, format_speed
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
    show_waiting_message,
    speed_unit,
    time_window_picker,
)


def render() -> None:
    page_header("System Monitoring", "Processor, memory and disk activity on this computer.")
    minutes = time_window_picker("system_window")
    live(lambda: _live_section(minutes))


def _live_section(minutes: int) -> None:
    collector = get_collector()
    sample = collector.latest()
    if sample is None:
        show_waiting_message()
        return
    system = sample.system
    settings = collector.settings
    cpu = get_cpu_info()

    metric_row(
        [
            ("CPU usage", format_percent(system.cpu_percent), "Average of all cores"),
            ("Physical cores", str(cpu["physical_cores"] or "N/A"), None),
            ("Logical cores", str(cpu["logical_cores"] or "N/A"), "Includes hyper-threading"),
            (
                "CPU frequency",
                f"{cpu['frequency_mhz'] / 1000:.2f} GHz" if cpu["frequency_mhz"] else "N/A",
                "Some computers do not report this",
            ),
        ]
    )
    metric_row(
        [
            ("RAM usage", format_percent(system.ram_percent), None),
            ("RAM in use", format_bytes(system.ram_used), None),
            ("Available RAM", format_bytes(system.ram_available), None),
            ("Total RAM", format_bytes(system.ram_total), None),
        ]
    )
    metric_row(
        [
            ("Disk usage", format_percent(system.disk_percent), "System drive"),
            ("Disk read", format_speed(sample.disk_read_speed), "All physical disks"),
            ("Disk write", format_speed(sample.disk_write_speed), "All physical disks"),
            ("Uptime", format_duration(get_uptime_seconds()), get_os_name()),
        ]
    )

    history = collector.history_table(minutes)
    left, right = st.columns(2)
    with left:
        st.subheader("CPU usage")
        line_chart(
            history, [("cpu", "CPU", TEAL)], "%", "system_cpu",
            percent=True, limit=settings.cpu_threshold,
        )
    with right:
        st.subheader("RAM usage")
        line_chart(
            history, [("ram", "RAM", VIOLET)], "%", "system_ram",
            percent=True, limit=settings.ram_threshold,
        )

    left, right = st.columns(2)
    with left:
        st.subheader("Disk activity")
        if system.disk_read_bytes is None:
            st.info("This operating system does not report disk read/write activity.")
        else:
            scale, unit = speed_unit(history, ["disk_read", "disk_write"])
            line_chart(
                history,
                [("disk_read", "Read", BLUE), ("disk_write", "Write", ORANGE)],
                unit, "system_disk", scale=scale,
            )
            st.caption(
                f"Total since boot: {format_bytes(system.disk_read_bytes)} read, "
                f"{format_bytes(system.disk_write_bytes)} written."
            )
    with right:
        st.subheader("Usage per core")
        cores = pd.DataFrame(
            {
                "Core": [f"Core {number}" for number in range(len(system.cpu_per_core))],
                "Usage": system.cpu_per_core,
            }
        )
        st.dataframe(
            cores,
            hide_index=True,
            width="stretch",
            height=min(270, 38 + 35 * len(cores)),
            column_config={
                "Usage": st.column_config.ProgressColumn(
                    format="%.1f%%", min_value=0, max_value=100
                )
            },
        )
