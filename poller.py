import asyncio
import json
import os
import random
import signal
from typing import Any, Awaitable, Callable

DEFAULT_POLL_INTERVAL = int(os.getenv("POLL_INTERVAL_SEC", "300"))
DEFAULT_BACKOFF_BASE = int(os.getenv("BACKOFF_BASE_SEC", "10"))
DEFAULT_BACKOFF_MAX = int(os.getenv("BACKOFF_MAX_SEC", "600"))


def load_feed_sources() -> list[dict[str, Any]]:
    raw = os.getenv("FEED_SOURCES_JSON", "[]").strip()
    if not raw:
        return []
    parsed = json.loads(raw)
    if not isinstance(parsed, list):
        raise ValueError("FEED_SOURCES_JSON must be a JSON array.")
    return parsed


def compute_backoff_delay(
    failures: int,
    base_sec: int = DEFAULT_BACKOFF_BASE,
    max_sec: int = DEFAULT_BACKOFF_MAX,
    jitter_ratio: float = 0.2,
) -> float:
    """Exponential backoff capped at max_sec with bounded jitter."""
    exp_delay = min(max_sec, base_sec * (2 ** max(0, failures - 1)))
    jitter = exp_delay * jitter_ratio * random.uniform(-1.0, 1.0)
    return max(1.0, exp_delay + jitter)


async def run_polling_loop(
    poll_once: Callable[[], Awaitable[int]],
    stop_event: asyncio.Event,
    poll_interval_sec: int = DEFAULT_POLL_INTERVAL,
    backoff_base_sec: int = DEFAULT_BACKOFF_BASE,
    backoff_max_sec: int = DEFAULT_BACKOFF_MAX,
    on_success: Callable[[int, int, str | None], Awaitable[None]] | None = None,
    on_error: Callable[[Exception, int], Awaitable[None]] | None = None,
) -> None:
    """Runs poll_once continuously until stop_event is set."""
    failures = 0
    last_error: str | None = None

    while not stop_event.is_set():
        try:
            alerts_sent = await poll_once()
            prior_failures = failures
            prior_error = last_error
            failures = 0
            last_error = None
            wait_sec = float(poll_interval_sec)

            if on_success is not None:
                await on_success(alerts_sent, prior_failures, prior_error)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            failures += 1
            last_error = f"{type(exc).__name__}: {exc}"[:200]
            wait_sec = compute_backoff_delay(
                failures=failures,
                base_sec=backoff_base_sec,
                max_sec=backoff_max_sec,
            )
            print(f"[poller] Cycle error (attempt {failures}): {exc}. Backing off {wait_sec:.1f}s.")
            if on_error is not None:
                await on_error(exc, failures)

        if stop_event.is_set():
            break

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=wait_sec)
        except asyncio.TimeoutError:
            continue


def install_signal_handlers(loop: asyncio.AbstractEventLoop, stop_event: asyncio.Event) -> None:
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            signal.signal(sig, lambda *_: stop_event.set())
