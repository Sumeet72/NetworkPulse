"""Page 3: traffic totals, speeds and spikes for each network interface."""

import streamlit as st

from modules.anomaly_detector import find_spikes
from modules.network_monitor import ALL_INTERFACES, TrafficSpeed, is_loopback
from utils.helpers import format_bytes, format_megabits, format_speed
from views.shared import (
    BLUE,
    ORANGE,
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
    page_header("Network Traffic", "How much data this computer receives and sends.")
    sample = get_collector().latest()
    names = list(sample.counters) if sample else []

    left, right = st.columns(2)
    with left:
        interface = st.selectbox(
            "Network interface",
            names or [ALL_INTERFACES],
            format_func=lambda name: f"{name} (loopback)" if is_loopback(name) else name,
            key="network_interface",
            help="The combined view leaves out loopback, which never reaches the network.",
        )
    with right:
        minutes = time_window_picker("network_window")
    live(lambda: _live_section(interface, minutes))


def _live_section(interface: str, minutes: int) -> None:
    collector = get_collector()
    sample = collector.latest()
    if sample is None:
        show_waiting_message()
        return
    counters = sample.counters.get(interface)
    if counters is None:
        st.warning(
            f"{interface} is not available right now. It may be unplugged or switched off. "
            "Choose another interface, or wait for it to return.",
            icon=":material/lan:",
        )
        return
    speed = sample.speeds.get(interface, TrafficSpeed())

    metric_row(
        [
            ("Incoming speed", format_speed(speed.download), format_megabits(speed.download)),
            ("Outgoing speed", format_speed(speed.upload), format_megabits(speed.upload)),
        ]
    )
    metric_row(
        [
            ("Bytes received", format_bytes(counters.bytes_received),
             f"Exactly {counters.bytes_received:,} bytes"),
            ("Bytes sent", format_bytes(counters.bytes_sent),
             f"Exactly {counters.bytes_sent:,} bytes"),
            ("Packets received", f"{counters.packets_received:,}", None),
            ("Packets sent", f"{counters.packets_sent:,}", None),
        ]
    )

    history = collector.history_table(minutes, interface)
    settings = collector.settings
    # Spikes near the left edge also need earlier samples as their baseline,
    # so they are searched in the full hour and then cut to the chart period.
    full = collector.history_table(60, interface)
    spike_count = 0
    for column, title, color in [
        ("download", "Incoming traffic", BLUE),
        ("upload", "Outgoing traffic", ORANGE),
    ]:
        values = [None if value != value else value for value in full[column]]  # NaN -> None
        flags = find_spikes(values, settings)
        flags = flags[len(flags) - len(history) :] if len(history) else []
        spike_count += sum(flags)
        st.subheader(title)
        scale, unit = speed_unit(history, [column])
        line_chart(
            history, [(column, title, color)], unit, f"network_{column}",
            scale=scale, spikes=flags, height=240,
        )
    st.caption(
        f"{spike_count} spike samples in this period. A spike is at least "
        f"{settings.spike_multiplier:g} times the average of the previous "
        f"{settings.baseline_samples} samples and at least {settings.spike_min_mb:g} MB/s. "
        "You can change these rules on the Alerts & Anomalies page."
    )
