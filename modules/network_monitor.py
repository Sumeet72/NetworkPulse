"""
Reads network interface counters and turns them into speeds.

Only totals (bytes and packets) are read from the operating system.
Packet contents are never captured.
"""

import re
import socket
from dataclasses import dataclass

import psutil

from utils.helpers import calculate_rate

# Label used for the combined traffic of every real interface.
ALL_INTERFACES = "All interfaces"

# Loopback is called "lo" on Linux, "lo0" on macOS and
# "Loopback Pseudo-Interface 1" on Windows.
_LOOPBACK_PATTERN = re.compile(r"^lo\d*$|loopback", re.IGNORECASE)


@dataclass
class TrafficCounters:
    """Cumulative totals since the interface started."""

    bytes_sent: int = 0
    bytes_received: int = 0
    packets_sent: int = 0
    packets_received: int = 0


@dataclass
class TrafficSpeed:
    """Transfer speed in bytes per second. None means 'not measured yet'."""

    download: float | None = None
    upload: float | None = None


def is_loopback(interface_name: str) -> bool:
    return bool(_LOOPBACK_PATTERN.search(interface_name))


def read_traffic_counters() -> dict[str, TrafficCounters]:
    """
    Read counters for every interface, plus a combined "All interfaces" entry.

    The combined total leaves out loopback. Loopback traffic is the computer
    talking to itself (this dashboard does that too!) and never reaches the
    network, so counting it would show traffic that does not exist.

    Returns an empty dictionary when the OS reports no interfaces.
    """
    try:
        per_interface = psutil.net_io_counters(pernic=True)
    except (OSError, RuntimeError):
        return {}
    if not per_interface:
        return {}

    counters = {
        name: TrafficCounters(
            bytes_sent=raw.bytes_sent,
            bytes_received=raw.bytes_recv,
            packets_sent=raw.packets_sent,
            packets_received=raw.packets_recv,
        )
        for name, raw in per_interface.items()
    }
    real = [item for name, item in counters.items() if not is_loopback(name)]
    total = TrafficCounters(
        bytes_sent=sum(item.bytes_sent for item in real),
        bytes_received=sum(item.bytes_received for item in real),
        packets_sent=sum(item.packets_sent for item in real),
        packets_received=sum(item.packets_received for item in real),
    )
    return {ALL_INTERFACES: total, **counters}


def calculate_speeds(
    current: dict[str, TrafficCounters],
    previous: dict[str, TrafficCounters],
    elapsed_seconds: float,
) -> dict[str, TrafficSpeed]:
    """
    Calculate the speed of each interface between two readings.

    Example: 10,000,000 bytes received earlier, 12,000,000 now, 2 seconds apart
             -> (12,000,000 - 10,000,000) / 2 = 1,000,000 bytes per second.

    The real elapsed time is used, not the configured refresh interval,
    because a busy computer may take the next reading slightly late.
    """
    speeds = {}
    for name, now in current.items():
        before = previous.get(name)
        if before is None:  # The interface has just appeared.
            speeds[name] = TrafficSpeed()
            continue
        speeds[name] = TrafficSpeed(
            download=calculate_rate(now.bytes_received, before.bytes_received, elapsed_seconds),
            upload=calculate_rate(now.bytes_sent, before.bytes_sent, elapsed_seconds),
        )

    # The combined speed is the sum of each interface's speed. Subtracting the
    # combined counters instead would show a huge false spike when an adapter
    # is plugged in, because its whole history would be added in one step.
    if ALL_INTERFACES in current and previous:
        real = [s for n, s in speeds.items() if n != ALL_INTERFACES and not is_loopback(n)]
        downloads = [s.download for s in real if s.download is not None]
        uploads = [s.upload for s in real if s.upload is not None]
        speeds[ALL_INTERFACES] = TrafficSpeed(
            download=sum(downloads) if downloads else None,
            upload=sum(uploads) if uploads else None,
        )
    return speeds


def get_interface_details() -> list[dict]:
    """List each interface with its addresses, state and link speed."""
    try:
        addresses = psutil.net_if_addrs()
        stats = psutil.net_if_stats()
    except (OSError, RuntimeError):
        return []

    details = []
    for name, address_list in addresses.items():
        info = stats.get(name)
        ipv4 = [a.address for a in address_list if a.family == socket.AF_INET]
        ipv6 = [a.address.split("%")[0] for a in address_list if a.family == socket.AF_INET6]
        mac = [a.address for a in address_list if a.family == psutil.AF_LINK]
        details.append(
            {
                "Interface": name,
                "Status": "Unknown" if info is None else ("Up" if info.isup else "Down"),
                "IPv4": ", ".join(ipv4) or "-",
                "IPv6": ", ".join(ipv6) or "-",
                "MAC address": mac[0] if mac else "-",
                # psutil reports 0 when the link speed is unknown.
                "Link speed": f"{info.speed} Mbps" if info and info.speed else "Unknown",
                "MTU": info.mtu if info else None,
            }
        )
    return sorted(details, key=lambda item: (item["Status"] != "Up", item["Interface"]))
