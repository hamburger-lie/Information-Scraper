import time


class RateLimiter:
    def __init__(self, delay_seconds: float = 3.0) -> None:
        self.delay_seconds = delay_seconds
        self._last_call = 0.0

    def wait(self) -> None:
        elapsed = time.monotonic() - self._last_call
        if elapsed < self.delay_seconds:
            time.sleep(self.delay_seconds - elapsed)
        self._last_call = time.monotonic()
