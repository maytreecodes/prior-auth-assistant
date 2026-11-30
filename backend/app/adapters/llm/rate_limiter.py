"""Client-side sliding-window rate limiter, one per provider (design §10)."""

import threading
import time
from collections import deque
from collections.abc import Callable

WINDOW_SECONDS = 60.0


class RateLimiter:
    def __init__(
        self,
        per_minute: int,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if per_minute <= 0:
            raise ValueError("per_minute must be positive")
        self._limit = per_minute
        self._clock = clock
        self._sleep = sleep
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()  # safe if the worker ever runs threads

    def acquire(self) -> None:
        """Block until one more call fits in the last 60 seconds, then record it."""
        with self._lock:
            self._acquire_locked()

    def _acquire_locked(self) -> None:
        now = self._clock()
        while self._calls and now - self._calls[0] >= WINDOW_SECONDS:
            self._calls.popleft()
        if len(self._calls) >= self._limit:
            self._sleep(WINDOW_SECONDS - (now - self._calls[0]))
            self._calls.popleft()
            now = self._clock()
        self._calls.append(now)
