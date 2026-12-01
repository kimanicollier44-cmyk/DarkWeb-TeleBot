<p align="center">
  <img src="1796032339545.jpg" alt="DarkWeb-TeleBot" width="720">
</p>

# DarkWeb-TeleBot

**Automated Threat Intel & OSINT Monitoring, delivered to Telegram.**

DarkWeb-TeleBot polls configured threat-intelligence and OSINT sources through a Tor proxy sidecar, removes duplicate findings, and dispatches alerts to an authorized Telegram admin chat. It also reports its own health, so you know when the pipeline is down and when it recovers.

![Python](https://img.shields.io/badge/python-3.x-blue)
![Docker](https://img.shields.io/badge/docker-compose-2496ED)
![Tests](https://img.shields.io/badge/tests-unittest-brightgreen)

---

## Table of Contents

- [Features](#features)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [Configuration](#configuration)
- [Bot Commands](#bot-commands)
- [Monitoring & Status Alerts](#monitoring--status-alerts)
- [Testing](#testing)
- [Security Notes](#security-notes)

---

## Features

- **Tor proxy sidecar**: all source traffic is routed through an isolated Tor container on an internal-only Docker network.
- **Feed monitoring**: pluggable source modules (`sources/feed_monitor.py`) for collecting new items.
- **Deduplication engine**: PostgreSQL-backed dedup (`dedup.py`) so the same finding is never alerted twice.
- **Resilient poller**: configurable poll interval with exponential backoff and a max cap on repeated failures (`poller.py`).
- **Graceful shutdown**: handles `SIGINT` and `SIGTERM` and stops cleanly.
- **Admin-only access**: the bot answers only authorized admin users; everyone else gets "Access denied."
- **Self-health reporting**: failure alerts, recovery notices, and periodic status summaries (`status.py`).
- **CI**: GitHub Actions workflow runs the test suite on every push (`.github/workflows/tests.yml`).

## Architecture

```
            +---------------------------+
            |        Telegram Bot       |  <- /start, /status (admin only)
            |   bot.py / bot/main.py    |
            +-------------+-------------+
                          ^
                          | alerts + status
+-------------------------+--------------------------+
|                    Worker pipeline                 |
|  poller.py -> worker.py -> dedup.py -> status.py   |
+------------+--------------------+------------------+
             |                    |
             v                    v
   +------------------+   +------------------+
   |  tor-proxy       |   |  db (Postgres 15)|
   |  (sidecar)       |   |  dedup storage   |
   +------------------+   +------------------+
```

Docker networking:

| Network        | Type     | Purpose                                      |
| -------------- | -------- | -------------------------------------------- |
| `tor_internal` | internal | Isolated link between services and Tor proxy |
| `egress_net`   | bridge   | Outbound access for the Tor proxy only       |

Persistent volumes: `postgres_data`, `tor_data`.

## Project Structure

```
DarkWeb-TeleBot/
├── .github/workflows/tests.yml   # CI: run tests
├── bot/
│   └── main.py                   # Telegram dispatcher (aiogram), /start and /status
├── sources/
│   ├── __init__.py
│   └── feed_monitor.py           # Source/feed collection
├── tests/
│   ├── test_dedup.py
│   ├── test_poller.py
│   └── test_status.py
├── bot.py                        # Bot entry point
├── poller.py                     # Polling loop, backoff, signal handlers
├── worker.py                     # Scraper/collection workers
├── dedup.py                      # Deduplication engine
├── status.py                     # Health tracking + Telegram status alerts
├── Dockerfile
├── docker-compose.yml            # tor-proxy + db + bot services
├── env.example                   # Environment template
├── requirements.txt
└── README.md
```

## Getting Started

### Prerequisites

- Docker and Docker Compose
- A Telegram bot token from [@BotFather](https://t.me/BotFather)
- Your Telegram user/chat ID (for admin access)

### Installation

```bash
git clone https://github.com/kimanicollier44-cmyk/DarkWeb-TeleBot.git
cd DarkWeb-TeleBot

cp env.example .env
# edit .env with your values

docker compose up -d --build
```

View logs:

```bash
docker compose logs -f
```

Stop:

```bash
docker compose down
```

### Run locally (without Docker)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python bot.py
```

> Local runs still need a reachable Tor proxy and PostgreSQL instance.

## Configuration

Copy `env.example` to `.env` and fill in the values. Typical settings include:

| Variable           | Description                                  |
| ------------------ | -------------------------------------------- |
| `BOT_TOKEN`        | Telegram bot token from BotFather            |
| `ADMIN_IDS`        | Authorized Telegram user ID(s)               |
| `CHAT_ID`          | Chat that receives alerts and status updates |
| `DATABASE_URL`     | PostgreSQL connection string                 |
| `TOR_PROXY`        | Tor SOCKS proxy address                      |
| `POLL_INTERVAL_SEC`| Seconds between polling cycles (default 300) |

> Exact variable names are defined in `env.example`; treat the table above as a guide and keep `env.example` as the source of truth.

Poller defaults: poll interval **300s**, backoff base **5s**, backoff cap **60s**.

## Bot Commands

| Command   | Access | Description                                                                 |
| --------- | ------ | --------------------------------------------------------------------------- |
| `/start`  | Admin  | Confirms the bot is active: "Security Core Active. Use /status for pipeline health." |
| `/status` | Admin  | Shows pipeline health: Tor proxy sidecar, DB deduplication engine, scraper workers  |

Non-admin users receive: `Access denied. Unauthorized entity.`

## Monitoring & Status Alerts

`status.py` sends three kinds of Telegram messages to the configured chat:

- **Failure alert**: sent when polling cycles fail consecutively.
- **Recovered**: sent when the pipeline recovers, with prior failed attempts and the last error.
- **Status Summary**: periodic report with uptime, poll cycles, alerts dispatched, and current failures.

## Testing

```bash
python -m unittest discover tests
```

Tests cover the dedup engine, the polling/backoff loop, and status reporting. They also run automatically through GitHub Actions.

## Security Notes

- The Tor proxy runs on an **internal Docker network**; only the proxy has egress.
- Never commit your `.env` file or bot token.
- Restrict `ADMIN_IDS` to people you trust.
- Use this tool only for lawful security research, threat-intelligence, and defensive monitoring, and respect the terms and laws that apply to the sources you monitor.

## License

Add your license here.
