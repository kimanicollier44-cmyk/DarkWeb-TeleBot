import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from status import BotStatusTracker


class TestBotStatusTracker(unittest.IsolatedAsyncioTestCase):
    def test_counters_and_recovery_flag(self) -> None:
        tracker = BotStatusTracker(chat_id="12345", status_interval_sec=600, notify_recovery=True)
        tracker.record_failure(ConnectionError("tor down"))
        tracker.record_failure(TimeoutError("read timed out"))
        self.assertEqual(tracker.consecutive_failures, 2)
        self.assertEqual(tracker.total_cycles, 2)

        recovered = tracker.record_success(alerts_sent_this_cycle=2)
        self.assertTrue(recovered)
        self.assertEqual(tracker.consecutive_failures, 0)
        self.assertIsNone(tracker.last_error)
        self.assertEqual(tracker.total_alerts_sent, 2)
        self.assertEqual(tracker.total_cycles, 3)

        # Second consecutive success should not report recovery again
        self.assertFalse(tracker.record_success(alerts_sent_this_cycle=0))

    async def test_sends_recovery_and_periodic_status_messages(self) -> None:
        tracker = BotStatusTracker(chat_id="12345", status_interval_sec=60, notify_recovery=True)
        bot = MagicMock()
        bot.send_message = AsyncMock()

        await tracker.send_recovery_notice(bot, prior_failures=2, prior_error="TimeoutError: boom")
        self.assertEqual(bot.send_message.await_count, 1)
        self.assertIn("Recovered", bot.send_message.call_args.kwargs["text"])

        advanced_time = tracker.last_status_monotonic + 125.0
        with patch("status.time.monotonic", return_value=advanced_time):
            self.assertTrue(tracker.should_send_periodic_status())
            await tracker.send_periodic_status(bot)
            self.assertEqual(tracker.last_status_monotonic, advanced_time)

        self.assertEqual(bot.send_message.await_count, 2)
        self.assertIn("Status Summary", bot.send_message.call_args.kwargs["text"])


if __name__ == "__main__":
    unittest.main()
