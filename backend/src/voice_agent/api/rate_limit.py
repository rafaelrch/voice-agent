import math
import time
from collections import deque
from collections.abc import Callable


class SlidingWindowLimiter:
    def __init__(
        self,
        limit: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit < 1:
            raise ValueError("limit precisa ser pelo menos 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds precisa ser maior que zero")

        self.limit = limit
        self.window_seconds = window_seconds
        self.clock = clock
        self._timestamps: dict[str, deque[float]] = {}

    def _drop_expired(self, key: str, now: float) -> None:
        timestamps = self._timestamps.get(key)
        if timestamps is None:
            return

        oldest_allowed = now - self.window_seconds
        while timestamps and timestamps[0] <= oldest_allowed:
            timestamps.popleft()

        if not timestamps:
            del self._timestamps[key]

    def retry_after(self, key: str) -> int:
        now = self.clock()
        self._drop_expired(key, now)

        timestamps = self._timestamps.get(key)
        if timestamps is None or len(timestamps) < self.limit:
            return 0

        return max(1, math.ceil(timestamps[0] + self.window_seconds - now))

    def record(self, key: str) -> None:
        now = self.clock()
        for known_key in list(self._timestamps):
            self._drop_expired(known_key, now)

        self._timestamps.setdefault(key, deque()).append(now)
