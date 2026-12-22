# NetworkPulse

**Network monitoring, traffic analysis and anomaly detection for your own computer.**

NetworkPulse is a Python dashboard that measures CPU, memory, disk and network activity in real time, keeps a history, and raises an alert when something unusual happens. Every number on the screen is measured on the computer it runs on.

![Overview page](assets/screenshots/overview.png)

## Problem statement

When a computer or its connection feels slow, the cause is hard to see. Is the CPU busy? Is a program using all the bandwidth? Is the internet down? The answers are spread over several system tools, and most of them do not keep a history. NetworkPulse puts them in one place and records them over time.

## Objectives

- Measure system and network activity through standard operating system APIs.
- Turn raw byte counters into upload and download speeds.
- Detect overload, sudden traffic increases and lost connectivity with clear rules.
- Store history that can be filtered, charted and exported.
- Stay light enough that the monitor does not disturb what it measures.

## Features

| Page | What it shows |
|---|---|
| Overview | CPU, RAM, disk, speeds, total traffic, online status, active alerts |
| System Monitoring | CPU per core, memory, disk read/write speed, uptime, trends |
| Network Traffic | Bytes, packets and speed for each interface, with spikes marked |
| Connectivity Diagnostics | Hostname, IP address, interfaces, ping with response time and packet loss |
| Process Monitoring | Top processes by CPU and RAM (read-only) |
| Alerts & Anomalies | Active alerts, alert log, adjustable rules |
| Reports & History | Time filters, trends, CSV export, text summary |

## Technology stack

| Tool | Used for |
|---|---|
| Python 3.11+ | Everything |
| Streamlit | Dashboard |
| psutil | System, network and process measurements |
| Pandas | History, filters and summaries |
| Plotly | Interactive charts |
| `socket`, `subprocess`, `csv`, `threading` (standard library) | Host details, ping, storage, background collection |
| pytest | Automated tests |

## Installation

You need Python 3.11 or newer. Run these commands inside the `NetworkPulse` folder.

**Windows**

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

If PowerShell refuses to run the activation script, run `Set-ExecutionPolicy -Scope Process Bypass` in that window first. It only affects that window.

**Linux and macOS**

```
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Running

```
streamlit run app.py
```

The dashboard opens at `http://localhost:8501`. Measuring starts when the page is first opened, and continues until you stop the app with `Ctrl+C`, even if you close the browser tab.

## Architecture

```
          Operating system (counters, process list, ping command)
                                 |
        +------------------------+-------------------------+
        |                        |                         |
 system_monitor.py       network_monitor.py          connectivity.py
        |                        |                         |
        +------------> collector.py <----------------------+
                 (2 background threads, 1 lock)
                   |             |              |
        anomaly_detector.py   memory       data_storage.py
             (alerts)      (last 1800     (monitoring_history.csv)
                   |         samples)            |
                   |             |       report_generator.py
                   +-------------+--------------+
                                 |
                    views/ (Streamlit pages) <- app.py
```

1. The **sampler thread** takes one sample every refresh interval (2 seconds by default).
2. Speeds are calculated by comparing it with the previous sample.
3. The anomaly detector checks the sample against every rule.
4. The sample is kept in memory for live charts and added to the CSV file.
5. The pages only *read* these results. They never measure CPU or traffic themselves.

A separate **connectivity thread** checks the internet connection every 15 seconds. It can wait several seconds for an answer while offline, and must not delay the sampler.

**Why use a background collector?** Streamlit runs the page script again on every click and refresh. If the pages measured things themselves, two open tabs would shorten each other's intervals and give wrong speeds, and nothing would be recorded with no page open.

### Folder structure

```
NetworkPulse/
├── app.py                     Page setup, navigation, sidebar
├── config.py                  All default settings
├── requirements.txt           Packages needed to run
├── requirements-dev.txt       Adds pytest
├── pytest.ini
├── .streamlit/config.toml     Dark theme, localhost only
├── modules/                   Monitoring logic (no Streamlit here)
│   ├── collector.py           Background threads that tie everything together
│   ├── system_monitor.py      CPU, RAM, disk, uptime
│   ├── network_monitor.py     Counters, speeds, interfaces
│   ├── connectivity.py        Host details, online check, ping
│   ├── process_monitor.py     Process list
│   ├── anomaly_detector.py    Rules and alerts
│   └── report_generator.py    Summaries and exports
├── views/                     One file per dashboard page
│   ├── shared.py              Charts, cards and alerts used by all pages
│   └── overview.py, system.py, network.py, diagnostics.py,
│       processes.py, alerts.py, reports.py
├── utils/
│   ├── helpers.py             Formatting and the rate formula
│   └── data_storage.py        CSV reading and writing
├── tests/                     Automated tests
├── assets/                    Logo and screenshots
└── data/monitoring_history.csv   Created when the app runs
```

## Modules explained

**`system_monitor.py`** reads CPU, memory and disk values. psutil calculates CPU % between two calls, so the first reading is thrown away.

**`network_monitor.py`** reads the byte and packet counters of each interface and calculates speeds. The combined view leaves out loopback, because that traffic never leaves the computer.

**`connectivity.py`** validates the host, builds the correct ping command for Windows, Linux or macOS, and runs it without `shell=True`. It counts the replies itself, because Windows reports "Destination host unreachable" as a received packet. If ping is not installed, it times a TCP connection instead and says so.

**`process_monitor.py`** lists processes. It handles processes that end or deny access while they are being read. It cannot stop a process.

**`anomaly_detector.py`** checks the rules below. A problem creates one alert with a start, a peak and an end, not a new alert for every sample.

**`data_storage.py`** appends to the CSV file, skips damaged rows, removes data older than 7 days at startup, and reports a locked file (for example one open in Excel) instead of crashing.

**`report_generator.py`** calculates summaries and prepares long histories for charts.

### Alert rules

| Type | Rule | Default | Severity |
|---|---|---|---|
| Threshold | CPU above limit | 80% | Warning |
| Threshold | RAM above limit | 85% | Warning |
| Threshold | Disk above limit | 90% | Warning |
| Threshold | Upload or download above limit | 10 MB/s | Warning |
| Anomaly | Speed at least 3 times the average of the last 30 samples, and at least 0.5 MB/s | see left | Warning |
| Connectivity | No test server can be reached | - | Critical |

A **threshold warning** means a value crossed a line that *you* chose. An **anomaly** means the traffic is unusual compared with *its own measured recent average*. Both are simple rules. The project does not use machine learning.

## Networking concepts in simple language

- **Packet:** Data is cut into small pieces before it is sent. Each piece is a packet with an address label.
- **Byte and bit:** 1 byte is 8 bits. Files are measured in bytes, internet plans in bits, so a 100 Mbps connection moves at most about 12.5 million bytes per second.
- **Bandwidth and throughput:** Bandwidth is how wide the road is. Throughput is how many cars actually pass. NetworkPulse measures throughput.
- **Latency:** The time a packet needs to travel. Ping shows the time there *and* back.
- **Packet loss:** The share of packets that never arrive. 1 lost out of 4 is 25%.
- **IP address:** The address of a device on a network, such as `192.168.1.10`.
- **Network interface:** The connection point between a computer and a network, such as Wi-Fi or Ethernet.
- **Loopback (`127.0.0.1`):** A virtual interface a computer uses to talk to itself.
- **DNS:** The phone book that turns `example.com` into an IP address.

### How speed is calculated

Operating systems do not report "speed", only the total bytes since startup:

```
speed = (bytes now - bytes before) / seconds between the readings

(12,000,000 - 10,000,000) / 2 s = 1,000,000 bytes per second = 8 Mbps
```

## Screenshots

These are real measurements from a Linux test machine during a large download. Replace them with screenshots from your own computer.

**Network Traffic**
![Network Traffic](assets/screenshots/network.png)

**Alerts & Anomalies**
![Alerts](assets/screenshots/alerts.png)

**System Monitoring**
![System Monitoring](assets/screenshots/system.png)

**Process Monitoring**
![Process Monitoring](assets/screenshots/processes.png)

**Reports & History**
![Reports](assets/screenshots/reports.png)

## Example output

A summary downloaded from the Reports page:

```
NetworkPulse monitoring summary
===============================

Computer            vm
Report created      2026-12-22 21:06:07
Period start        2026-12-22 21:04:38
Period end          2026-12-22 21:06:07
Time monitored      1m 29s
Samples             43

CPU average         18.4%
CPU peak            68.8%
RAM average         5.2%
RAM peak            5.8%
Disk used (latest)  18.1%

Download average    5.5 MB/s
Download peak       82.5 MB/s
Upload average      8.7 KB/s
Upload peak         132.9 KB/s
Data downloaded     461.0 MB
Data uploaded       737.0 KB
```

CSV columns: `timestamp, cpu_percent, ram_percent, disk_percent, upload_speed_bps, download_speed_bps, bytes_sent, bytes_received`. Speeds are in bytes per second.

## Testing

```
pip install -r requirements-dev.txt
python -m pytest
```

The tests cover the calculations, all seven pages, ping output from Windows, Linux and macOS, invalid input, offline behaviour, damaged files and more. Tests that need Linux files or the ping command are skipped where those are missing.

### Check it yourself

| Check | How | Expected |
|---|---|---|
| CPU and RAM | Compare with Task Manager, `top` or Activity Monitor | Similar values (a few % apart, as they measure at different moments) |
| Byte counters | Windows: `netstat -e`. Linux: `cat /proc/net/dev`. macOS: `netstat -ib` | Close to the Network Traffic page |
| Speed | Start a large download | Incoming speed rises, and a spike is marked |
| Reachable host | Ping `127.0.0.1` | Reachable, 0% loss |
| Unreachable host | Ping `192.0.2.1` (reserved, never used) | Not reachable, 100% loss |
| Threshold alert | Alerts page > Alert rules > set RAM to 1 | A "High RAM usage" warning after the next sample |
| Offline | Turn off Wi-Fi and wait up to 25 seconds | A critical "No internet connection" alert |

## Limitations

- It monitors only the computer it runs on, and only totals. It does not see which website or program uses the traffic.
- It runs one copy at a time. Two copies would write to the same CSV file.
- VPN and virtual adapters can count the same data twice in "All interfaces". Select one interface for exact numbers.
- Some networks block ping or the test servers. A host can then look unreachable, or the computer offline, although it works.
- Samples are averages over the refresh interval. A spike shorter than that looks lower than it was.
- Some values are missing on some systems, such as CPU frequency on certain computers or disk activity on some virtual machines. They are shown as "N/A".
- Some processes hide details from normal users, mainly on Windows and macOS.
- Changed alert rules and the alert log last until the app is restarted.
- The full app has been run on Linux. The Windows and macOS ping commands and output are covered by automated tests, not by a run on those systems.

## Future improvements

- Send alerts by email or chat.
- Store history in SQLite for faster queries over long periods.
- Save changed alert rules.
- Send samples from several devices to one server over MQTT, a common IoT protocol.
- Use separate baselines for different times of day.

## Privacy

NetworkPulse never captures packet contents, passwords or other devices' traffic, and does not scan networks. Data stays in the `data` folder. The dashboard is only reachable from the same computer. The connection check contacts `1.1.1.1` and `8.8.8.8` without sending any data about you.
