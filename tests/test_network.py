import os
import socket
import threading
import time
from types import SimpleNamespace

import psutil
import pytest

from modules import network_monitor as nm
from modules.network_monitor import ALL_INTERFACES, TrafficCounters, calculate_speeds


def test_speed_calculation():
    before = {"eth0": TrafficCounters(1_000, 10_000_000)}
    after = {"eth0": TrafficCounters(5_000, 12_000_000)}
    speed = calculate_speeds(after, before, elapsed_seconds=2)["eth0"]
    assert speed.download == 1_000_000
    assert speed.upload == 2_000


def test_first_reading_has_no_speed():
    speed = calculate_speeds({"eth0": TrafficCounters(1, 1)}, {}, 1)["eth0"]
    assert speed.download is None and speed.upload is None


def test_new_adapter_does_not_create_false_spike():
    before = {ALL_INTERFACES: TrafficCounters(0, 1_000), "eth0": TrafficCounters(0, 1_000)}
    after = {
        ALL_INTERFACES: TrafficCounters(0, 9_000_002_000),
        "eth0": TrafficCounters(0, 2_000),
        "usb0": TrafficCounters(0, 9_000_000_000),  # Just plugged in.
    }
    assert calculate_speeds(after, before, 1)[ALL_INTERFACES].download == 1_000


@pytest.mark.parametrize(
    "name, expected",
    [("lo", True), ("lo0", True), ("Loopback Pseudo-Interface 1", True),
     ("eth0", False), ("Wi-Fi", False), ("Local Area Connection", False)],
)
def test_loopback_names(name, expected):
    assert nm.is_loopback(name) is expected


def test_total_leaves_out_loopback(monkeypatch):
    def raw(sent, received):
        return SimpleNamespace(
            bytes_sent=sent, bytes_recv=received, packets_sent=1, packets_recv=1
        )

    fake = {"lo": raw(500, 500), "eth0": raw(10, 20), "wlan0": raw(1, 2)}
    monkeypatch.setattr(psutil, "net_io_counters", lambda pernic: fake)
    total = nm.read_traffic_counters()[ALL_INTERFACES]
    assert (total.bytes_sent, total.bytes_received) == (11, 22)


def test_no_interfaces(monkeypatch):
    monkeypatch.setattr(psutil, "net_io_counters", lambda pernic: {})
    assert nm.read_traffic_counters() == {}
    assert calculate_speeds({}, {}, 1) == {}


@pytest.mark.skipif(not os.path.exists("/proc/net/dev"), reason="Linux only")
def test_counters_agree_with_linux_kernel():
    def read_kernel():
        with open("/proc/net/dev") as file:
            rows = [line.split(":") for line in file.readlines()[2:]]
        return {name.strip(): [int(n) for n in values.split()] for name, values in rows}

    before = read_kernel()
    ours = nm.read_traffic_counters()
    after = read_kernel()
    for name in before:
        assert before[name][0] <= ours[name].bytes_received <= after[name][0]
        assert before[name][8] <= ours[name].bytes_sent <= after[name][8]


def test_measured_speed_matches_real_transfer():
    """Send a known amount over loopback and compare it with the counters."""
    size = 20 * 1024 * 1024
    names = [n for n in nm.read_traffic_counters() if nm.is_loopback(n)]
    if not names:
        pytest.skip("This system does not report loopback traffic (for example Windows)")
    loopback = names[0]

    with socket.create_server(("127.0.0.1", 0)) as server:
        def receive():
            connection, _ = server.accept()
            with connection:
                while connection.recv(65536):
                    pass

        receiver = threading.Thread(target=receive)
        receiver.start()
        before, start = nm.read_traffic_counters(), time.monotonic()
        with socket.create_connection(server.getsockname()) as client:
            client.sendall(b"x" * size)
        receiver.join()
        after, elapsed = nm.read_traffic_counters(), time.monotonic() - start

    speed = calculate_speeds(after, before, elapsed)[loopback]
    # Packet headers add a little, so allow 10% extra.
    assert size <= speed.download * elapsed <= size * 1.10
