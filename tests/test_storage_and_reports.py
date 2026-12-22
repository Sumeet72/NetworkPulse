import io
from datetime import datetime, timedelta

import pandas as pd
import pytest

from modules.report_generator import (
    build_summary,
    history_to_csv,
    prepare_for_chart,
    summary_to_text,
)
from utils.data_storage import CSV_COLUMNS, HistoryStore, empty_history

NOW = datetime.now().replace(microsecond=0)


def row(when, cpu=10.0, download=1000.0):
    return dict(zip(CSV_COLUMNS, [when.isoformat(), cpu, 50.0, 60.0, 100.0, download, 5, 9]))


@pytest.fixture
def store(tmp_path):
    return HistoryStore(tmp_path / "data" / "history.csv")


def test_missing_and_empty_file(store):
    assert store.load().empty
    store.path.parent.mkdir()
    store.path.touch()
    assert store.load().empty
    assert store.append(row(NOW))
    assert len(store.load()) == 1


def test_write_read_and_filter(store):
    for minutes in [60, 30, 0]:
        store.append(row(NOW - timedelta(minutes=minutes), cpu=float(minutes)))
    assert list(store.load()["cpu_percent"]) == [60, 30, 0]
    assert len(store.load(start=NOW - timedelta(minutes=45))) == 2
    middle = store.load(NOW - timedelta(minutes=45), NOW - timedelta(minutes=15))
    assert list(middle["cpu_percent"]) == [30]
    assert store.load(start=NOW + timedelta(days=1)).empty


def test_damaged_rows_are_skipped(store):
    store.append(row(NOW))
    with open(store.path, "a") as file:
        file.write("not a date,abc,,,,,,\n1,2,3,4,5,6,7,8,9,10,11\n" + NOW.isoformat())
    store.append(row(NOW))  # The previous line had no newline at its end.
    assert len(store.load()) == 2


def test_unknown_file_format_is_backed_up(store):
    store.path.parent.mkdir()
    store.path.write_text("a,b\n1,2\n")
    store.append(row(NOW))
    assert len(store.load()) == 1
    assert len(list(store.path.parent.glob("*backup*"))) == 1


def test_locked_file_reports_error_instead_of_crashing(store, monkeypatch):
    def locked(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("builtins.open", locked)
    assert store.append(row(NOW)) is False
    assert "Permission denied" in store.last_error


def test_old_rows_are_removed(store):
    store.append(row(NOW - timedelta(days=8)))
    store.append(row(NOW))
    assert store.remove_old_rows(days=7) == 1
    store.append(row(NOW))
    assert len(store.load()) == 2


def history(speeds, gap=10):
    rows = [row(NOW + timedelta(seconds=i * gap), cpu=i, download=s)
            for i, s in enumerate(speeds)]
    frame = pd.DataFrame(rows)
    frame["timestamp"] = pd.to_datetime(frame["timestamp"])
    return frame


def test_summary_calculations():
    summary = build_summary(history([None, 1000.0, 3000.0]))
    assert summary["cpu_average"] == 1
    assert summary["cpu_peak"] == 2
    assert summary["download_average"] == 2000
    assert summary["downloaded_bytes"] == 1000 * 10 + 3000 * 10  # speed x time
    assert summary["monitored_seconds"] == 20
    text = summary_to_text(summary, "my-pc")
    assert "my-pc" in text and "CPU peak" in text


def test_time_when_app_was_closed_is_not_counted():
    summary = build_summary(history([1000.0, 1000.0], gap=3600))
    assert summary["downloaded_bytes"] == 0
    assert summary["monitored_seconds"] == 0


def test_summary_of_empty_history():
    assert build_summary(empty_history()) is None


def test_exported_csv_can_be_read_back():
    original = history([1.0, 2.0])
    copy = pd.read_csv(io.BytesIO(history_to_csv(original)))
    assert list(copy.columns) == CSV_COLUMNS
    assert list(copy["download_speed_bps"]) == [1.0, 2.0]


def test_chart_data_is_reduced_and_shows_gaps():
    long = history([5.0] * 5000, gap=2)
    reduced = prepare_for_chart(long, max_points=500)
    assert len(reduced) <= 502
    assert reduced["cpu_percent"].mean() == pytest.approx(long["cpu_percent"].mean(), rel=0.01)

    broken = pd.concat([history([1.0, 1.0]), history([1.0]).assign(
        timestamp=NOW + timedelta(hours=1))], ignore_index=True)
    assert prepare_for_chart(broken)["cpu_percent"].isna().sum() == 1
    assert prepare_for_chart(empty_history()).empty
