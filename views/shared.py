"""Building blocks used by several dashboard pages."""

from collections.abc import Callable

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import HISTORY_FILE
from modules.anomaly_detector import CRITICAL, Alert
from modules.collector import MonitoringCollector
from modules.process_monitor import ProcessMonitor
from utils.data_storage import HistoryStore

# Each measurement keeps its colour on every page. The set was checked
# for colour-blind readers on this dark background.
BLUE = "#338ced"  # download / read
ORANGE = "#e76624"  # upload / write / disk usage
TEAL = "#00a888"  # CPU
VIOLET = "#9887ef"  # RAM
WARNING_COLOR = "#fbb315"
GRID_COLOR = "#28303a"
TEXT_COLOR = "#a9b2bd"

TIME_WINDOWS = {"5 min": 5, "15 min": 15, "60 min": 60}


@st.cache_resource(show_spinner="Starting monitoring...")
def get_collector() -> MonitoringCollector:
    """Create the collector once. All pages and browser tabs share it."""
    collector = MonitoringCollector(HistoryStore(HISTORY_FILE))
    collector.start()
    return collector


@st.cache_resource
def get_process_monitor() -> ProcessMonitor:
    return ProcessMonitor()


def live(render: Callable[[], None]) -> None:
    """
    Draw a section and redraw only that section at every refresh interval.

    st.fragment avoids reloading the whole page, so the sidebar, open menus
    and text the user is typing are left alone.
    """
    st.fragment(render, run_every=get_collector().settings.refresh_seconds)()


def page_header(title: str, description: str) -> None:
    st.title(title)
    st.caption(description)


def metric_row(items: list[tuple[str, str, str | None]]) -> None:
    """Show a row of metric cards. Each item is (label, value, help text)."""
    for column, (label, value, help_text) in zip(st.columns(len(items)), items):
        column.metric(label, value, help=help_text, border=True)


def time_window_picker(key: str) -> int:
    """Let the user choose how many minutes a live chart shows."""
    choice = st.segmented_control(
        "Chart period", list(TIME_WINDOWS), default="5 min", key=key
    )
    return TIME_WINDOWS[choice or "5 min"]


def show_waiting_message() -> None:
    error = get_collector().last_error
    if error:
        st.error(f"Monitoring data could not be collected. {error}", icon=":material/error:")
    else:
        st.info(
            "Collecting the first measurements. They appear here in a few seconds.",
            icon=":material/hourglass_empty:",
        )


def show_alert(alert: Alert) -> None:
    box, icon = (
        (st.error, ":material/error:")
        if alert.severity == CRITICAL
        else (st.warning, ":material/warning:")
    )
    box(
        f"**{alert.severity}: {alert.title}** ({alert.category})  \n"
        f"{alert.message} Since {alert.started_at:%H:%M:%S}.",
        icon=icon,
    )


def speed_unit(table: pd.DataFrame, columns: list[str]) -> tuple[float, str]:
    """Pick KB/s or MB/s for a chart, depending on its largest value."""
    peak = table[columns].max().max()
    return (1024**2, "MB/s") if pd.notna(peak) and peak >= 1024**2 else (1024, "KB/s")


def line_chart(
    table: pd.DataFrame,
    series: list[tuple[str, str, str]],
    unit: str,
    key: str,
    scale: float = 1,
    percent: bool = False,
    limit: float | None = None,
    spikes: list[bool] | None = None,
    height: int = 270,
) -> None:
    """
    Draw an interactive line chart. `series` is a list of (column, label, colour).

    limit   draws a dashed line at a warning threshold
    spikes  marks the points where the first series spiked
    """
    figure = go.Figure()
    for column, label, color in series:
        figure.add_trace(
            go.Scatter(
                x=table["timestamp"],
                y=table[column] / scale,
                name=label,
                mode="lines",
                line={"color": color, "width": 2},
                hovertemplate="%{y:.1f} " + unit,
            )
        )
    if spikes and any(spikes):
        column = series[0][0]
        figure.add_trace(
            go.Scatter(
                x=table.loc[spikes, "timestamp"],
                y=table.loc[spikes, column] / scale,
                name="Spike",
                mode="markers",
                marker={"color": WARNING_COLOR, "size": 10, "symbol": "triangle-up"},
                hovertemplate="%{y:.1f} " + unit,
            )
        )
    if limit is not None:
        figure.add_hline(
            y=limit,
            line={"color": WARNING_COLOR, "width": 1, "dash": "dash"},
            annotation={"text": f"Limit {limit:g}%", "font": {"color": TEXT_COLOR, "size": 12}},
            annotation_position="top left",
        )
    figure.update_layout(
        height=height,
        margin={"l": 8, "r": 8, "t": 30, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": TEXT_COLOR, "size": 13},
        hovermode="x unified",
        hoverlabel={"bgcolor": "#151a21", "bordercolor": GRID_COLOR},
        showlegend=len(figure.data) > 1,
        legend={"orientation": "h", "y": 1.14, "x": 1, "xanchor": "right"},
        uirevision=key,  # Keeps the user's zoom when new data arrives.
    )
    figure.update_xaxes(showgrid=False, linecolor=GRID_COLOR, automargin=True)
    figure.update_yaxes(
        title={"text": unit, "standoff": 8},
        automargin=True,  # Makes room for the axis labels.
        gridcolor=GRID_COLOR,
        zeroline=False,
        range=[0, 102] if percent else None,
        rangemode="tozero",
    )
    st.plotly_chart(
        figure, key=key, theme=None, width="stretch", config={"displaylogo": False}
    )
