"""Uzak sunucu monitor agent - sadece API, UI yok. Headless calisir."""

import os
import subprocess
import time
import socket
import platform
import urllib.request
from flask import Flask, jsonify, request
import psutil

app = Flask(__name__)

API_KEY = os.environ.get("MONITOR_API_KEY", "garage-monitor-2026")

HISTORY_SIZE = 120
history = {"timestamps": [], "cpu": [], "ram": [], "net_sent": [], "net_recv": []}
_last_net = None
_last_time = None

LOG_SOURCES = {
    "syslog": "/var/log/syslog",
    "auth": "/var/log/auth.log",
    "kern": "/var/log/kern.log",
    "dmesg": "/var/log/dmesg",
}


@app.before_request
def check_api_key():
    if request.endpoint == "health":
        return
    key = request.headers.get("X-API-Key") or request.args.get("key")
    if key != API_KEY:
        return jsonify({"ok": False, "msg": "unauthorized"}), 401


def _collect_snapshot():
    global _last_net, _last_time
    now = time.time()
    cpu = psutil.cpu_percent(interval=0)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    net = psutil.net_io_counters()

    net_sent_speed = 0.0
    net_recv_speed = 0.0
    if _last_net and _last_time:
        dt = now - _last_time
        if dt > 0:
            net_sent_speed = round((net.bytes_sent - _last_net.bytes_sent) * 8 / dt / 1_000_000, 2)
            net_recv_speed = round((net.bytes_recv - _last_net.bytes_recv) * 8 / dt / 1_000_000, 2)
    _last_net = net
    _last_time = now

    snapshot = {
        "ts": int(now * 1000),
        "cpu": cpu,
        "ram_percent": mem.percent,
        "ram_used_gb": round(mem.used / (1024**3), 2),
        "ram_total_gb": round(mem.total / (1024**3), 2),
        "disk_percent": disk.percent,
        "disk_used_gb": round(disk.used / (1024**3), 1),
        "disk_total_gb": round(disk.total / (1024**3), 1),
        "net_sent_mbps": net_sent_speed,
        "net_recv_mbps": net_recv_speed,
        "uptime_seconds": int(now - psutil.boot_time()),
    }

    history["timestamps"].append(snapshot["ts"])
    history["cpu"].append(cpu)
    history["ram"].append(mem.percent)
    history["net_sent"].append(net_sent_speed)
    history["net_recv"].append(net_recv_speed)

    for key in history:
        if len(history[key]) > HISTORY_SIZE:
            history[key] = history[key][-HISTORY_SIZE:]

    return snapshot


def _get_top_processes(n=8):
    procs = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
        try:
            info = p.info
            if info["cpu_percent"] is not None:
                procs.append(info)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    procs.sort(key=lambda x: (x["cpu_percent"] or 0) + (x["memory_percent"] or 0), reverse=True)
    return procs[:n]


def _get_external_ip():
    for url in ["https://api.ipify.org", "https://ifconfig.me/ip", "https://icanhazip.com"]:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "curl/7.0"})
            with urllib.request.urlopen(req, timeout=3) as resp:
                return resp.read().decode().strip()
        except Exception:
            continue
    return "N/A"


_external_ip = None


def _get_listening_ports():
    ports = []
    for conn in psutil.net_connections(kind="inet"):
        if conn.status == "LISTEN" and conn.laddr:
            port = conn.laddr.port
            addr = conn.laddr.ip
            pname = ""
            if conn.pid:
                try:
                    pname = psutil.Process(conn.pid).name()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            ports.append({"port": port, "addr": addr, "pid": conn.pid, "process": pname})
    seen = set()
    unique = []
    for p in sorted(ports, key=lambda x: x["port"]):
        if p["port"] not in seen:
            seen.add(p["port"])
            unique.append(p)
    return unique


def _get_server_info():
    global _external_ip
    if _external_ip is None:
        _external_ip = _get_external_ip()

    hostname = socket.gethostname()
    try:
        ip = socket.gethostbyname(hostname)
    except socket.gaierror:
        ip = "N/A"
    ips = []
    for name, addrs in psutil.net_if_addrs().items():
        for addr in addrs:
            if addr.family == socket.AF_INET and not addr.address.startswith("127."):
                ips.append({"iface": name, "ip": addr.address})
    return {
        "hostname": hostname,
        "ip": ips[0]["ip"] if ips else ip,
        "external_ip": _external_ip,
        "all_ips": ips,
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
    }


def _read_log_tail(filepath, lines=50):
    try:
        result = subprocess.run(
            ["tail", "-n", str(lines), filepath],
            capture_output=True, text=True, timeout=5
        )
        return result.stdout.strip().split("\n") if result.stdout.strip() else []
    except (subprocess.TimeoutExpired, FileNotFoundError, PermissionError):
        return []


def _read_journalctl(lines=50):
    try:
        result = subprocess.run(
            ["journalctl", "--no-pager", "-n", str(lines), "--output=short-iso"],
            capture_output=True, text=True, timeout=5
        )
        return result.stdout.strip().split("\n") if result.stdout.strip() else []
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return []


@app.route("/health")
def health():
    return jsonify({"ok": True})


@app.route("/api/metrics")
def metrics():
    snapshot = _collect_snapshot()
    snapshot["processes"] = _get_top_processes()
    snapshot["history"] = history
    snapshot["cpu_count"] = psutil.cpu_count()
    snapshot["server"] = _get_server_info()
    snapshot["ports"] = _get_listening_ports()
    return jsonify(snapshot)


@app.route("/api/logs")
def logs():
    source = request.args.get("source", "syslog")
    lines = min(int(request.args.get("lines", 80)), 500)

    if source == "journalctl":
        log_lines = _read_journalctl(lines=lines)
    elif source in LOG_SOURCES:
        log_lines = _read_log_tail(LOG_SOURCES[source], lines=lines)
    else:
        log_lines = []

    available = [name for name, path in LOG_SOURCES.items() if os.path.exists(path)]
    available.append("journalctl")

    return jsonify({"ok": True, "source": source, "lines": log_lines, "available": available})


if __name__ == "__main__":
    psutil.cpu_percent(interval=0)
    _collect_snapshot()
    print("Monitor Agent: http://0.0.0.0:9091")
    app.run(host="0.0.0.0", port=9091, debug=False)
