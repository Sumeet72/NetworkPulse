"""
Connectivity checks: host details, an online/offline check and ping.

Security note: user input is validated first, and commands are passed to
subprocess as a list without shell=True. The input can therefore never be
interpreted as an extra command or as a ping option.
"""

import ipaddress
import os
import platform
import re
import socket
import subprocess
import time
from dataclasses import dataclass, field

from config import (
    CONNECTIVITY_TARGETS,
    CONNECTIVITY_TIMEOUT_SECONDS,
    PING_MAX_COUNT,
    PING_TIMEOUT_SECONDS,
)

# One part of a hostname: letters, digits and hyphens, no hyphen at the ends.
_HOST_LABEL = re.compile(r"^(?!-)[A-Za-z0-9-]{1,63}(?<!-)$")

# Matches "time=12.3 ms", "time<1ms" and translated versions like "Zeit=12ms".
_REPLY_TIME = re.compile(r"[=<]\s*(\d+(?:[.,]\d+)?)\s*ms", re.IGNORECASE)


@dataclass
class PingResult:
    host: str
    reachable: bool = False
    sent: int = 0
    received: int = 0
    times_ms: list[float] = field(default_factory=list)
    method: str = "ICMP ping"
    error: str | None = None
    raw_output: str = ""

    @property
    def packet_loss_percent(self) -> float | None:
        """Packet loss = lost packets / sent packets x 100."""
        if self.sent == 0:
            return None
        return (self.sent - self.received) / self.sent * 100

    @property
    def average_ms(self) -> float | None:
        return sum(self.times_ms) / len(self.times_ms) if self.times_ms else None


# ----------------------------------------------------------- Host details ---
def get_hostname() -> str:
    try:
        return socket.gethostname()
    except OSError:
        return "Unknown"


def get_local_ip() -> str:
    """
    Return the IP address this computer uses to reach the network.

    connect() on a UDP socket sends nothing. It only makes the operating system
    choose a route, and we then read which local address it picked.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        pass  # No route: the computer is probably offline.
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "Not available"


# ----------------------------------------------------------- Online check ---
def check_internet(
    targets: list[tuple[str, int]] | None = None,
    timeout: float = CONNECTIVITY_TIMEOUT_SECONDS,
) -> bool:
    """Return True if a TCP connection to at least one target succeeds."""
    for address in CONNECTIVITY_TARGETS if targets is None else targets:
        try:
            with socket.create_connection(address, timeout=timeout):
                return True
        except OSError:
            continue
    return False


# ------------------------------------------------------------------- Ping ---
def validate_host(user_input: str) -> str:
    """Return a cleaned hostname or IP address, or raise ValueError."""
    host = user_input.strip()
    if not host:
        raise ValueError("Enter a hostname or IP address.")
    if "://" in host or "/" in host:
        raise ValueError("Enter only the host, for example example.com, not a full URL.")
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass  # Not an IP address, so check it as a hostname.

    labels = host.removesuffix(".").split(".")
    if len(host) > 253 or not all(_HOST_LABEL.match(label) for label in labels):
        raise ValueError("That is not a valid hostname or IP address.")
    if labels[-1].isdigit():  # e.g. 999.1.1.1 or 192.168.1
        raise ValueError("That is not a valid IP address.")
    return host


def build_ping_command(host: str, count: int, system: str | None = None) -> list[str]:
    """
    Build the ping command for the current operating system.

    Windows : -n = number of packets, -w = timeout in milliseconds
    Linux   : -c = number of packets, -W = timeout in seconds
    macOS   : -c = number of packets, -W = timeout in milliseconds
    """
    system = system or platform.system()
    timeout = PING_TIMEOUT_SECONDS
    if system == "Windows":
        return ["ping", "-n", str(count), "-w", str(timeout * 1000), host]
    if system == "Darwin":
        if ":" in host:  # macOS has a separate command for IPv6.
            return ["ping6", "-c", str(count), host]
        return ["ping", "-c", str(count), "-W", str(timeout * 1000), host]
    return ["ping", "-c", str(count), "-W", str(timeout), host]


def parse_ping_times(output: str) -> list[float]:
    """
    Extract the response time of every reply from ping's output.

    We count replies ourselves instead of reading ping's summary, because:
      * the summary is translated on non-English systems,
      * Windows counts "Destination host unreachable" as a received packet.

    A reply line contains exactly one time. The Windows summary line
    ("Minimum = 1ms, Maximum = 3ms, Average = 2ms") has three, so it is skipped.
    """
    times = []
    for line in output.splitlines():
        matches = _REPLY_TIME.findall(line)
        if len(matches) == 1 and "DUP!" not in line:
            times.append(float(matches[0].replace(",", ".")))
    return times


def ping_host(user_input: str, count: int = 4) -> PingResult:
    """Ping a host. Raises ValueError for invalid input, never for network errors."""
    host = validate_host(user_input)
    count = max(1, min(int(count), PING_MAX_COUNT))

    try:
        completed = subprocess.run(
            build_ping_command(host, count),
            capture_output=True,
            text=True,
            errors="replace",
            # Worst case: every packet times out, plus time for a DNS lookup.
            timeout=count * (PING_TIMEOUT_SECONDS + 1) + 10,
            env={**os.environ, "LC_ALL": "C"},  # Ask for English output.
            # Stops a console window from flashing up on Windows.
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,  # ping returns an error code when a host is down.
        )
    except (FileNotFoundError, PermissionError):
        return tcp_ping(host, count)  # Safe alternative when ping is missing.
    except subprocess.TimeoutExpired:
        return PingResult(host, sent=count, error="The ping command took too long.")

    output = (completed.stdout + "\n" + completed.stderr).strip()
    times = parse_ping_times(completed.stdout)[:count]
    result = PingResult(
        host=host,
        reachable=bool(times),
        sent=count,
        received=len(times),
        times_ms=times,
        raw_output=output,
    )
    if not times:
        result.error = explain_ping_failure(host)
    return result


def explain_ping_failure(host: str) -> str:
    """Tell a DNS problem (name not found) apart from a host that is silent."""
    try:
        socket.getaddrinfo(host, None)
    except OSError:
        return "The hostname could not be resolved to an IP address (DNS lookup failed)."
    return "No replies received. The host may be down, or a firewall may block ping."


def tcp_ping(host: str, count: int, port: int = 443) -> PingResult:
    """
    Alternative used when the ping command is not installed.

    It times how long a TCP connection takes. "Connection refused" also proves
    the host is reachable, because the host itself sent that answer.
    """
    result = PingResult(host, sent=count, method=f"TCP connection to port {port}")
    for _ in range(count):
        start = time.perf_counter()
        try:
            with socket.create_connection((host, port), timeout=PING_TIMEOUT_SECONDS):
                pass
        except ConnectionRefusedError:
            pass
        except OSError:
            continue
        result.times_ms.append((time.perf_counter() - start) * 1000)
    result.received = len(result.times_ms)
    result.reachable = result.received > 0
    if not result.reachable:
        result.error = explain_ping_failure(host)
    return result
