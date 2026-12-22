import pytest

from utils.helpers import (
    calculate_rate,
    format_bytes,
    format_duration,
    format_megabits,
    format_milliseconds,
    format_percent,
    format_speed,
)


@pytest.mark.parametrize(
    "value, expected",
    [(0, "0 B"), (1023, "1023 B"), (1024, "1.0 KB"), (1536, "1.5 KB"),
     (5 * 1024**3, "5.0 GB"), (None, "N/A")],
)
def test_format_bytes(value, expected):
    assert format_bytes(value) == expected


def test_other_formats():
    assert format_speed(2048) == "2.0 KB/s"
    assert format_megabits(1_000_000) == "8.00 Mbps"  # 1 byte = 8 bits
    assert format_percent(12.34) == "12.3%"
    assert format_milliseconds(0.04) == "0.04 ms"
    assert format_milliseconds(12.34) == "12.3 ms"
    assert format_duration(42) == "42s"
    assert format_duration(2 * 86400 + 3 * 3600 + 15 * 60) == "2d 3h 15m"


def test_rate_is_difference_divided_by_time():
    assert calculate_rate(12_000_000, 10_000_000, 2) == 1_000_000


@pytest.mark.parametrize(
    "current, previous, elapsed",
    [(100, None, 1), (None, 100, 1), (100, 50, 0), (50, 100, 1)],
    ids=["first reading", "counter missing", "no time passed", "counter was reset"],
)
def test_rate_is_none_when_it_cannot_be_measured(current, previous, elapsed):
    assert calculate_rate(current, previous, elapsed) is None
