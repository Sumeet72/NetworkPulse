"""Turns stored history into summaries, chart data and downloadable files."""

from datetime import datetime

import pandas as pd

from config import APP_NAME
from utils.helpers import format_bytes, format_duration, format_percent, format_speed

# Samples further apart than this mean that monitoring was not running.
GAP_SECONDS = 90


def _clean(value) -> float | None:
    return None if pd.isna(value) else float(value)


def build_summary(history: pd.DataFrame) -> dict | None:
    """Calculate averages, peaks and transferred data. None if there is no data."""
    if history.empty:
        return None

    seconds_between = history["timestamp"].diff().dt.total_seconds()
    was_running = seconds_between <= GAP_SECONDS

    def transferred(speed_column: str) -> float:
        # bytes = speed x time. Adding this up for each pair of samples counts
        # only what was measured, and still works if a reboot resets the
        # operating system's counters to zero.
        return float((history[speed_column] * seconds_between)[was_running].sum())

    return {
        "start": history["timestamp"].iloc[0].to_pydatetime(),
        "end": history["timestamp"].iloc[-1].to_pydatetime(),
        "samples": len(history),
        "monitored_seconds": float(seconds_between[was_running].sum()),
        "cpu_average": _clean(history["cpu_percent"].mean()),
        "cpu_peak": _clean(history["cpu_percent"].max()),
        "ram_average": _clean(history["ram_percent"].mean()),
        "ram_peak": _clean(history["ram_percent"].max()),
        "disk_latest": _clean(history["disk_percent"].iloc[-1]),
        "download_average": _clean(history["download_speed_bps"].mean()),
        "download_peak": _clean(history["download_speed_bps"].max()),
        "upload_average": _clean(history["upload_speed_bps"].mean()),
        "upload_peak": _clean(history["upload_speed_bps"].max()),
        "downloaded_bytes": transferred("download_speed_bps"),
        "uploaded_bytes": transferred("upload_speed_bps"),
    }


def summary_to_text(summary: dict, hostname: str) -> str:
    """Create the plain-text report offered for download."""
    time_format = "%Y-%m-%d %H:%M:%S"
    rows = [
        ("Computer", hostname),
        ("Report created", datetime.now().strftime(time_format)),
        ("Period start", summary["start"].strftime(time_format)),
        ("Period end", summary["end"].strftime(time_format)),
        ("Time monitored", format_duration(summary["monitored_seconds"])),
        ("Samples", f"{summary['samples']:,}"),
        None,
        ("CPU average", format_percent(summary["cpu_average"])),
        ("CPU peak", format_percent(summary["cpu_peak"])),
        ("RAM average", format_percent(summary["ram_average"])),
        ("RAM peak", format_percent(summary["ram_peak"])),
        ("Disk used (latest)", format_percent(summary["disk_latest"])),
        None,
        ("Download average", format_speed(summary["download_average"])),
        ("Download peak", format_speed(summary["download_peak"])),
        ("Upload average", format_speed(summary["upload_average"])),
        ("Upload peak", format_speed(summary["upload_peak"])),
        ("Data downloaded", format_bytes(summary["downloaded_bytes"])),
        ("Data uploaded", format_bytes(summary["uploaded_bytes"])),
    ]
    title = f"{APP_NAME} monitoring summary"
    lines = [title, "=" * len(title), ""]
    lines += ["" if row is None else f"{row[0]:<20}{row[1]}" for row in rows]
    return "\n".join(lines) + "\n"


def history_to_csv(history: pd.DataFrame) -> bytes:
    return history.to_csv(index=False).encode("utf-8")


def prepare_for_chart(history: pd.DataFrame, max_points: int = 1000) -> pd.DataFrame:
    """
    Make long histories quick to draw.

    Above `max_points` rows, samples are averaged into equal time slots. An
    empty row is added where monitoring was not running, so the chart shows a
    gap instead of a line through time that was never measured.
    """
    if history.empty:
        return history
    data = history
    slot_seconds = 0.0
    if len(data) > max_points:
        span = (data["timestamp"].iloc[-1] - data["timestamp"].iloc[0]).total_seconds()
        slot_seconds = max(1.0, span / max_points)
        slots = data["timestamp"].dt.floor(f"{int(slot_seconds * 1000)}ms")
        data = data.drop(columns="timestamp").groupby(slots).mean().reset_index()

    gap = pd.Timedelta(seconds=max(GAP_SECONDS, slot_seconds * 3))
    after_gap = data["timestamp"].diff() > gap
    if after_gap.any():
        breaks = pd.DataFrame({"timestamp": data.loc[after_gap, "timestamp"]})
        breaks["timestamp"] -= pd.Timedelta(milliseconds=1)
        data = pd.concat([data, breaks]).sort_values("timestamp").reset_index(drop=True)
    return data
