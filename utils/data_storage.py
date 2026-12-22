"""Stores monitoring history in a CSV file and reads it back safely."""

import csv
import logging
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

CSV_COLUMNS = [
    "timestamp",
    "cpu_percent",
    "ram_percent",
    "disk_percent",
    "upload_speed_bps",  # bytes per second
    "download_speed_bps",  # bytes per second
    "bytes_sent",
    "bytes_received",
]


def empty_history() -> pd.DataFrame:
    frame = pd.DataFrame(columns=CSV_COLUMNS, dtype="float64")
    frame["timestamp"] = pd.to_datetime(frame["timestamp"])
    return frame


class HistoryStore:
    """Appends samples to a CSV file. Safe to use from several threads."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.last_error: str | None = None  # Shown in the dashboard.
        self._lock = threading.Lock()

    def append(self, row: dict) -> bool:
        """Add one row. Returns False instead of raising if the file is locked."""
        with self._lock:
            try:
                self._prepare_file()
                with open(self.path, "a", newline="", encoding="utf-8") as file:
                    csv.DictWriter(file, fieldnames=CSV_COLUMNS).writerow(row)
            except OSError as error:
                # Typical causes: file open in Excel, disk full, no permission.
                self.last_error = f"Could not write history: {error.strerror or error}"
                logger.warning(self.last_error)
                return False
            self.last_error = None
            return True

    def load(self, start: datetime | None = None, end: datetime | None = None) -> pd.DataFrame:
        """
        Read the history, optionally limited to a time period.

        Damaged rows are skipped. A missing or empty file gives an empty table.
        """
        with self._lock:
            frame = self._read()
        if start is not None:
            frame = frame[frame["timestamp"] >= start]
        if end is not None:
            frame = frame[frame["timestamp"] <= end]
        return frame.reset_index(drop=True)

    def remove_old_rows(self, days: int) -> int:
        """Delete rows older than `days`. Returns how many were removed."""
        with self._lock:
            frame = self._read()
            kept = frame[frame["timestamp"] >= datetime.now() - timedelta(days=days)]
            removed = len(frame) - len(kept)
            if removed == 0:
                return 0
            # Write a new file first and then swap it in, so a crash halfway
            # through can never destroy the existing history.
            temporary = self.path.with_suffix(".tmp")
            try:
                kept.to_csv(temporary, index=False, date_format="%Y-%m-%dT%H:%M:%S.%f")
                os.replace(temporary, self.path)
            except OSError as error:
                self.last_error = f"Could not clean up history: {error.strerror or error}"
                logger.warning(self.last_error)
                temporary.unlink(missing_ok=True)
                return 0
            return removed

    def _prepare_file(self) -> None:
        """Make sure the file exists, has the right header and ends in a newline."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        header = ",".join(CSV_COLUMNS)
        if self.path.exists() and self.path.stat().st_size > 0:
            with open(self.path, "rb") as file:
                first_line = file.readline().decode("utf-8", errors="replace").strip()
                file.seek(-1, os.SEEK_END)
                ends_with_newline = file.read(1) == b"\n"
            if first_line == header:
                if not ends_with_newline:  # The last write was interrupted.
                    with open(self.path, "a", encoding="utf-8") as file:
                        file.write("\n")
                return
            # Unknown format: keep it as a backup rather than overwriting it.
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self.path.rename(self.path.with_name(f"{self.path.stem}_backup_{stamp}.csv"))
        with open(self.path, "w", encoding="utf-8") as file:
            file.write(header + "\n")

    def _read(self) -> pd.DataFrame:
        try:
            frame = pd.read_csv(self.path, on_bad_lines="skip", encoding_errors="replace")
        except (FileNotFoundError, pd.errors.EmptyDataError):
            return empty_history()
        except (OSError, pd.errors.ParserError) as error:
            self.last_error = f"Could not read history: {error}"
            logger.warning(self.last_error)
            return empty_history()
        if list(frame.columns) != CSV_COLUMNS:
            return empty_history()

        frame["timestamp"] = pd.to_datetime(
            frame["timestamp"], errors="coerce", format="ISO8601"
        )
        for column in CSV_COLUMNS[1:]:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
        # A row without a time or a CPU value is damaged.
        frame = frame.dropna(subset=["timestamp", "cpu_percent"])
        return frame.sort_values("timestamp") if len(frame) else empty_history()
