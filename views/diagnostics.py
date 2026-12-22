"""Page 4: host details, interfaces and the ping tool."""

import pandas as pd
import streamlit as st

from config import PING_MAX_COUNT
from modules.connectivity import PingResult, get_hostname, get_local_ip, ping_host
from modules.network_monitor import get_interface_details
from utils.helpers import format_milliseconds, format_percent
from views.shared import get_collector, metric_row, page_header


def render() -> None:
    page_header(
        "Connectivity Diagnostics", "Check this computer's network setup and ping other hosts."
    )
    online = get_collector().online
    metric_row(
        [
            ("Hostname", get_hostname(), None),
            ("Local IP address", get_local_ip(), "The address used to reach the network"),
            (
                "Internet connection",
                "Checking" if online is None else ("Online" if online else "Offline"),
                "Checked every 15 seconds",
            ),
        ]
    )

    st.subheader("Ping a host")
    with st.form("ping_form", border=True):
        left, right = st.columns([3, 1])
        host = left.text_input(
            "Hostname or IP address", value="8.8.8.8", max_chars=253,
            help="Examples: 8.8.8.8, example.com, or your router's address",
        )
        count = right.number_input("Packets", 1, PING_MAX_COUNT, 4)
        submitted = st.form_submit_button("Run ping", type="primary")
    if submitted:
        st.session_state.pop("ping_result", None)
        try:
            with st.spinner("Waiting for replies..."):
                st.session_state["ping_result"] = ping_host(host, int(count))
        except ValueError as error:
            st.error(str(error), icon=":material/error:")
    if "ping_result" in st.session_state:
        _show_ping_result(st.session_state["ping_result"])

    st.subheader("Network interfaces")
    interfaces = get_interface_details()
    if interfaces:
        st.dataframe(pd.DataFrame(interfaces), hide_index=True, width="stretch")
    else:
        st.info("No network interfaces were found on this computer.", icon=":material/lan:")


def _show_ping_result(result: PingResult) -> None:
    if result.reachable:
        st.success(f"{result.host} is reachable.", icon=":material/check_circle:")
    else:
        st.error(f"{result.host} is not reachable. {result.error}", icon=":material/error:")
    times = result.times_ms
    metric_row(
        [
            ("Average response", format_milliseconds(result.average_ms) if times else "No reply", None),
            (
                "Fastest / slowest",
                f"{format_milliseconds(min(times))} / {format_milliseconds(max(times))}" if times else "No reply",
                None,
            ),
            ("Packet loss", format_percent(result.packet_loss_percent), None),
            ("Replies", f"{result.received} of {result.sent}", None),
        ]
    )
    st.caption(f"Method: {result.method}")
    if result.method != "ICMP ping":
        st.info("The ping command is not installed, so a TCP connection was timed instead.")
    if result.raw_output:
        with st.expander("Show ping output"):
            st.code(result.raw_output, language=None)
