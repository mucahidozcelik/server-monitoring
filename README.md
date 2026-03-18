# Server Monitoring

Lightweight, real-time server monitoring dashboard with multi-server support.

![Python](https://img.shields.io/badge/python-3.8+-blue) ![Flask](https://img.shields.io/badge/flask-lightweight-green)

## Features

- **Real-time metrics**: CPU, RAM, Disk, Network with live charts
- **Multi-server**: Monitor multiple servers from a single dashboard
- **Process list**: Top processes by CPU/RAM usage
- **Listening ports**: All open ports with process names
- **Server logs**: Syslog, auth, kern, dmesg, journalctl with live tailing
- **Server info**: Hostname, internal/external IP, OS, uptime, online/offline status
- **Dark theme UI** with responsive design

## Quick Start

### Main Dashboard (with UI)

```bash
pip install -r requirements.txt
python app.py
# Dashboard: http://localhost:9090
```

### Remote Agent (headless, API only)

Deploy `agent.py` on remote servers:

```bash
pip install flask psutil
python agent.py
# API: http://localhost:9091
```

## Adding Remote Servers

Edit the `SERVERS` list in `app.py`:

```python
SERVERS = [
    {"id": "local", "name": socket.gethostname(), "url": None},
    {"id": "server2", "name": "my-server", "url": "http://IP:9091", "api_key": "garage-monitor-2026"},
]
```

## API Endpoints

### Dashboard (app.py - port 9090)

| Method | Path | Description |
|--------|------|-------------|
| GET | `/` | Dashboard UI |
| GET | `/api/servers` | List servers with online status |
| GET | `/api/metrics?server=ID` | System metrics + history |
| GET | `/api/logs?server=ID&source=syslog` | Server logs |

### Agent (agent.py - port 9091)

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Health check (no auth) |
| GET | `/api/metrics` | System metrics (requires API key) |
| GET | `/api/logs?source=syslog` | Server logs (requires API key) |

API key is passed via `X-API-Key` header or `?key=` query param.

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `MONITOR_API_KEY` | `garage-monitor-2026` | API key for agent auth |

## Security Note

Change the default API key in production. The agent uses a simple API key for authentication.
