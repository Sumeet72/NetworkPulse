import shutil
import socket
import subprocess

import pytest

from modules import connectivity as con

LINUX = """PING 8.8.8.8 (8.8.8.8) 56(84) bytes of data.
64 bytes from 8.8.8.8: icmp_seq=1 ttl=117 time=12.3 ms
64 bytes from 8.8.8.8: icmp_seq=3 ttl=117 time=14.1 ms

--- 8.8.8.8 ping statistics ---
4 packets transmitted, 2 received, 50% packet loss, time 3004ms
rtt min/avg/max/mdev = 12.300/13.200/14.100/0.900 ms"""

MACOS = """PING 8.8.8.8 (8.8.8.8): 56 data bytes
64 bytes from 8.8.8.8: icmp_seq=0 ttl=117 time=12.345 ms
64 bytes from 8.8.8.8: icmp_seq=1 ttl=117 time=11.200 ms
round-trip min/avg/max/stddev = 11.200/11.772/12.345/0.573 ms"""

WINDOWS = """Pinging 192.168.1.1 with 32 bytes of data:
Reply from 192.168.1.1: bytes=32 time<1ms TTL=64
Reply from 192.168.1.1: bytes=32 time=3ms TTL=64
Request timed out.
    Packets: Sent = 3, Received = 2, Lost = 1 (33% loss),
    Minimum = 0ms, Maximum = 3ms, Average = 1ms"""

WINDOWS_GERMAN = """Antwort von 8.8.8.8: Bytes=32 Zeit=12ms TTL=117
    Minimum = 12ms, Maximum = 12ms, Mittelwert = 12ms"""

WINDOWS_UNREACHABLE = """Reply from 192.168.1.5: Destination host unreachable.
    Packets: Sent = 1, Received = 1, Lost = 0 (0% loss),"""


@pytest.mark.parametrize(
    "output, expected",
    [(LINUX, [12.3, 14.1]), (MACOS, [12.345, 11.2]), (WINDOWS, [1, 3]),
     (WINDOWS_GERMAN, [12]), (WINDOWS_UNREACHABLE, []), ("", [])],
    ids=["linux", "macos", "windows", "german windows", "unreachable", "empty"],
)
def test_parse_ping_times(output, expected):
    assert con.parse_ping_times(output) == expected


def test_ping_command_for_each_system():
    assert con.build_ping_command("h", 4, "Windows") == ["ping", "-n", "4", "-w", "2000", "h"]
    assert con.build_ping_command("h", 4, "Linux") == ["ping", "-c", "4", "-W", "2", "h"]
    assert con.build_ping_command("h", 4, "Darwin") == ["ping", "-c", "4", "-W", "2000", "h"]
    assert con.build_ping_command("::1", 4, "Darwin")[0] == "ping6"


@pytest.mark.parametrize("host", ["8.8.8.8", " example.com ", "localhost", "::1", "a-b.co.in"])
def test_valid_hosts(host):
    assert con.validate_host(host) == host.strip()


@pytest.mark.parametrize(
    "host",
    ["", "   ", "8.8.8.8; rm -rf /", "x && whoami", "$(whoami)", "`id`", "a|b", "-f", "--help",
     "https://example.com", "999.1.1.1", "192.168.1", "a..b", "x" * 300, "host\nname"],
)
def test_invalid_hosts_never_reach_the_command(host, monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("command was run"))
    with pytest.raises(ValueError):
        con.ping_host(host)


def test_packet_loss(monkeypatch):
    finished = subprocess.CompletedProcess([], 0, LINUX, "")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: finished)
    result = con.ping_host("8.8.8.8", 4)
    assert result.reachable
    assert result.packet_loss_percent == 50
    assert result.average_ms == pytest.approx(13.2)


@pytest.mark.skipif(shutil.which("ping") is None, reason="ping is not installed")
def test_real_ping_to_this_computer():
    result = con.ping_host("127.0.0.1", 2)
    assert result.reachable
    assert result.packet_loss_percent == 0
    assert len(result.times_ms) == 2


@pytest.mark.skipif(shutil.which("ping") is None, reason="ping is not installed")
def test_real_ping_to_unreachable_address():
    # 192.0.2.0/24 is reserved for documentation, so no host ever uses it.
    result = con.ping_host("192.0.2.123", 1)
    assert not result.reachable
    assert result.packet_loss_percent == 100
    assert result.error


def test_unknown_hostname():
    result = con.ping_host("does-not-exist.invalid", 1)
    assert not result.reachable
    assert "DNS" in result.error


def test_missing_ping_command_uses_tcp(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError("ping")

    monkeypatch.setattr(subprocess, "run", missing)
    result = con.ping_host("127.0.0.1", 2)
    assert result.method.startswith("TCP")
    assert result.reachable  # "Connection refused" is also an answer.


def test_internet_check():
    with socket.create_server(("127.0.0.1", 0)) as server:
        open_port = server.getsockname()
        assert con.check_internet([open_port], timeout=1) is True
    assert con.check_internet([open_port], timeout=1) is False  # Server closed.
    assert con.check_internet([], timeout=1) is False
