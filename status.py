import os
import time
from dataclasses import dataclass, field
from typing import Any

try:
    from telegram import Bot
except ModuleNotFoundError:
    Bot = Any  # type: ignore[misc,assignment]

DEFAULT_STATUS_INTERVAL_SEC = int(os.getenv("STATUS_INTERVAL_SEC", "3600"))
DEFAULT_NOTIFY_RECOVERY = os.getenv("NOTIFY_RECOVERY", "true").strip().lower() in ("1", "true", "yes", "on")


@dataclass
class BotStatusTracker:
    chat_id: str
    status_interval_sec: int = DEFAULT_STATUS_INTERVAL_SEC
    notify_recovery: bool = DEFAULT_NOTIFY_RECOVERY
    started_monotonic: float = field(default_factory=time.monotonic)
    last_status_monotonic: float = field(default_factory=time.monotonic)
    total_cycles: int = 0
    total_alerts_sent: int = 0
    consecutive_failures: int = 0
    last_error: str | None = None

    def record_success(self, alerts_sent_this_cycle: int = 0) -> bool:
        """
        Records a successful poll cycle and resets failure state.
        Returns True if the bot is recovering from prior errors.
        """
        recovered = self.consecutive_failures > 0
        self.total_cycles += 1
        self.total_alerts_sent += alerts_sent_this_cycle
        self.consecutive_failures = 0
        self.last_error = None
        return recovered

    def record_failure(self, exc: Exception) -> None:
        """Records a failed poll cycle and stores the latest error summary."""
        self.total_cycles += 1
        self.consecutive_failures += 1
        self.last_error = f"{type(exc).__name__}: {exc}"[:200]

    def should_send_periodic_status(self) -> bool:
        if self.status_interval_sec <= 0:
            return False
        return (time.monotonic() - self.last_status_monotonic) >= self.status_interval_sec

    async def send_recovery_notice(self, bot: Any, prior_failures: int, prior_error: str | None) -> None:
        if not self.notify_recovery:
            return
        msg = (
            "✅ *DarkWeb-TeleBot Recovered*\n"
            f"*Prior Failed Attempts:* {prior_failures}\n"
            f"*Last Error:* `{prior_error or 'Unknown'}`"
        )
        await bot.send_message(chat_id=self.chat_id, text=msg, parse_mode="Markdown")

    async def send_periodic_status(self, bot: Any) -> None:
        uptime_min = int((time.monotonic() - self.started_monotonic) // 60)
        msg = (
            "📊 *DarkWeb-TeleBot Status Summary*\n"
            f"*Uptime:* {uptime_min} min\n"
            f"*Poll Cycles:* {self.total_cycles}\n"
            f"*Alerts Dispatched:* {self.total_alerts_sent}\n"
            f"*Current Failures:* {self.consecutive_failures}"
        )
        await bot.send_message(chat_id=self.chat_id, text=msg, parse_mode="Markdown")
        self.last_status_monotonic = time.monotonic()
