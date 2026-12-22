"""
NetworkPulse: start the dashboard with

    streamlit run app.py

This file only sets up the page, the navigation and the sidebar.
Measurements are taken in modules/, and the pages are drawn in views/.
"""

import streamlit as st

from config import APP_NAME, APP_TAGLINE, PROJECT_DIR, REFRESH_OPTIONS_SECONDS
from views import alerts, diagnostics, network, overview, processes, reports, system
from views.shared import get_collector, live

PAGES = [
    (overview, "Overview", "dashboard"),
    (system, "System Monitoring", "memory"),
    (network, "Network Traffic", "swap_vert"),
    (diagnostics, "Connectivity Diagnostics", "network_ping"),
    (processes, "Process Monitoring", "list_alt"),
    (alerts, "Alerts & Anomalies", "notifications"),
    (reports, "Reports & History", "history"),
]


def show_sidebar() -> None:
    collector = get_collector()
    with st.sidebar:
        collector.settings.refresh_seconds = st.selectbox(
            "Refresh interval",
            REFRESH_OPTIONS_SECONDS,
            index=REFRESH_OPTIONS_SECONDS.index(collector.settings.refresh_seconds),
            format_func=lambda seconds: f"{seconds} second{'s' if seconds > 1 else ''}",
            help="How often measurements are taken and the page is updated.",
        )
        live(show_monitoring_status)


def show_monitoring_status() -> None:
    collector = get_collector()
    sample = collector.latest()
    if sample:
        st.caption(f"Last measurement: {sample.timestamp:%H:%M:%S}")
    if collector.last_error:
        st.error(f"Measurement failed. {collector.last_error}")
    if collector.store.last_error:
        st.warning(collector.store.last_error)


def main() -> None:
    st.set_page_config(
        page_title=APP_NAME,
        page_icon=":material/monitoring:",
        layout="wide",
        menu_items={"About": f"{APP_NAME}: {APP_TAGLINE}"},
    )
    st.logo(PROJECT_DIR / "assets" / "logo.svg", size="large")
    page = st.navigation(
        [
            st.Page(
                module.render,
                title=title,
                icon=f":material/{icon}:",
                url_path=module.__name__.split(".")[-1],
                default=module is overview,
            )
            for module, title, icon in PAGES
        ]
    )
    show_sidebar()
    page.run()


main()
