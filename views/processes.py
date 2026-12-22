"""Page 5: which programs use the most CPU and memory."""

import streamlit as st

from modules.process_monitor import top_processes
from views.shared import get_process_monitor, live, page_header


def render() -> None:
    page_header(
        "Process Monitoring",
        "Programs using the most resources. This page only reads information: "
        "it cannot stop a process.",
    )
    left, right = st.columns(2)
    with left:
        search = st.text_input("Filter by name", placeholder="For example: python")
    with right:
        limit = st.select_slider("Processes per table", [5, 10, 20, 50], value=10)
    live(lambda: _live_section(search.strip(), limit))


def _live_section(search: str, limit: int) -> None:
    table = get_process_monitor().read()
    total = len(table)
    if search:
        table = table[table["Name"].str.contains(search, case=False, regex=False)]
    if table.empty:
        st.info(
            f'No running process has "{search}" in its name.'
            if search
            else "The operating system did not return any processes.",
            icon=":material/search_off:",
        )
        return
    st.caption(
        f"{len(table)} of {total} running processes match the filter."
        if search
        else f"{total} processes are running."
    )

    for title, column in [("Top CPU usage", "CPU %"), ("Top RAM usage", "Memory %")]:
        st.subheader(title)
        st.dataframe(
            top_processes(table, column, limit),
            hide_index=True,
            width="stretch",
            key=f"processes_{column}",
            column_config={
                "PID": st.column_config.NumberColumn(format="%d"),
                "CPU %": st.column_config.NumberColumn(format="%.1f"),
                "Memory %": st.column_config.NumberColumn(format="%.1f"),
                "Memory (MB)": st.column_config.NumberColumn(format="%.1f"),
            },
        )
    st.caption(
        "CPU is a share of the whole computer (100% = all cores busy). An empty value means "
        "the operating system denied access to it."
    )
