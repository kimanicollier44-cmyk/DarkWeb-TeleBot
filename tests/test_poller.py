import asyncio
import unittest
from unittest.mock import patch
from poller import compute_backoff_delay, run_polling_loop


class TestPollerBackoff(unittest.TestCase):
    def test_backoff_grows_and_respects_max_cap(self) -> None:
        with patch("poller.random.uniform", return_value=0.0):
            d1 = compute_backoff_delay(failures=1, base_sec=10, max_sec=100)
            d2 = compute_backoff_delay(failures=2, base_sec=10, max_sec=100)
            d3 = compute_backoff_delay(failures=3, base_sec=10, max_sec=100)
            d8 = compute_backoff_delay(failures=8, base_sec=10, max_sec=100)

        self.assertEqual(d1, 10.0)
        self.assertEqual(d2, 20.0)
        self.assertEqual(d3, 40.0)
        self.assertEqual(d8, 100.0)


class TestPollerLoopAsync(unittest.IsolatedAsyncioTestCase):
    async def test_loop_backs_off_on_error_and_passes_prior_failure_on_recovery(self) -> None:
        stop_event = asyncio.Event()
        attempts = 0
        recorded_success: list[tuple[int, int, str | None]] = []
        recorded_errors: list[tuple[str, int]] = []
        waited_timeouts: list[float] = []

        async def poll_once() -> int:
            nonlocal attempts
            attempts += 1
            if attempts <= 2:
                raise RuntimeError("temporary feed timeout")
            return 3

        async def on_success(alerts_sent: int, prior_failures: int, prior_error: str | None) -> None:
            recorded_success.append((alerts_sent, prior_failures, prior_error))
            stop_event.set()

        async def on_error(exc: Exception, failures: int) -> None:
            recorded_errors.append((type(exc).__name__, failures))

        async def fast_wait_for(awaitable, timeout: float):
            # Cancel the unawaited stop_event.wait() coroutine cleanly in tests
            if hasattr(awaitable, "close"):
                awaitable.close()
            waited_timeouts.append(timeout)
            return None

        with patch("poller.random.uniform", return_value=0.0), patch(
            "poller.asyncio.wait_for", side_effect=fast_wait_for
        ):
            await run_polling_loop(
                poll_once=poll_once,
                stop_event=stop_event,
                poll_interval_sec=300,
                backoff_base_sec=5,
                backoff_max_sec=60,
                on_success=on_success,
                on_error=on_error,
            )

        self.assertEqual(attempts, 3)
        self.assertEqual(recorded_errors, [("RuntimeError", 1), ("RuntimeError", 2)])
        self.assertEqual(waited_timeouts, [5.0, 10.0])
        self.assertEqual(len(recorded_success), 1)
        self.assertEqual(recorded_success[0][0], 3)
        self.assertEqual(recorded_success[0][1], 2)
        self.assertIn("temporary feed timeout", recorded_success[0][2] or "")


if __name__ == "__main__":
    unittest.main()
