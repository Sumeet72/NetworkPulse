"""Small reusable functions for formatting and rate calculations."""

UNITS = ["B", "KB", "MB", "GB", "TB", "PB"]
NOT_AVAILABLE = "N/A"


def format_bytes(value: float | None) -> str:
    """Turn a byte count into readable text, e.g. 1536 -> '1.5 KB' (1 KB = 1024 B)."""
    if value is None:
        return NOT_AVAILABLE
    size = float(value)
    for unit in UNITS:
        if abs(size) < 1024 or unit == UNITS[-1]:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return NOT_AVAILABLE


def format_speed(bytes_per_second: float | None) -> str:
    """Format a transfer speed in bytes per second, e.g. '1.5 MB/s'."""
    if bytes_per_second is None:
        return NOT_AVAILABLE
    return f"{format_bytes(bytes_per_second)}/s"


def format_megabits(bytes_per_second: float | None) -> str:
    """
    Format a speed in megabits per second, the unit internet providers use.
    1 byte = 8 bits, and 1 megabit = 1,000,000 bits.
    """
    if bytes_per_second is None:
        return NOT_AVAILABLE
    return f"{bytes_per_second * 8 / 1_000_000:.2f} Mbps"


def format_percent(value: float | None) -> str:
    return NOT_AVAILABLE if value is None else f"{value:.1f}%"


def format_milliseconds(value: float) -> str:
    """Format a response time. Very short times need two decimals to be useful."""
    return f"{value:.2f} ms" if value < 1 else f"{value:.1f} ms"


def format_duration(seconds: float | None) -> str:
    """Format seconds as days, hours and minutes, e.g. '2d 3h 15m'."""
    if seconds is None:
        return NOT_AVAILABLE
    minutes, secs = divmod(int(max(0, seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days}d {hours}h {minutes}m"
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def calculate_rate(
    current: int | None, previous: int | None, elapsed_seconds: float
) -> float | None:
    """
    Convert two readings of a cumulative counter into a per-second rate.

        rate = (current - previous) / elapsed time

    Operating systems do not report "network speed". They only report how many
    bytes were transferred since boot, so speed must be calculated like this.

    Returns None ("not measured") instead of a misleading number when:
      * there is no previous reading yet,
      * no time has passed (we would divide by zero),
      * the counter went backwards, e.g. the network adapter was reset.
    """
    if current is None or previous is None or elapsed_seconds <= 0:
        return None
    if current < previous:
        return None
    return (current - previous) / elapsed_seconds
