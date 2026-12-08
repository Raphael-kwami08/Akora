"""Usage controls for the free tier: text validation, per-minute rate limit and a
daily generation allowance. In-memory for the MVP (single process); move the
counters to Redis/PostgreSQL if the app runs on more than one worker."""
import time
from collections import defaultdict, deque
from typing import Callable


class TextValidationError(ValueError):
    pass


class RateLimitExceeded(Exception):
    def __init__(self, message: str, retry_after: int):
        super().__init__(message)
        self.retry_after = retry_after


def validate_text(text: str, max_length: int) -> str:
    cleaned = text.strip()
    if not cleaned:
        raise TextValidationError("Please enter some text.")
    if len(cleaned) > max_length:
        raise TextValidationError(f"Text is too long ({len(cleaned)} characters). The limit is {max_length}.")
    return cleaned


class UsageLimiter:
    def __init__(self, per_window: int, window_seconds: int, per_day: int,
                 clock: Callable[[], float] = time.time):
        self.per_window = per_window
        self.window_seconds = window_seconds
        self.per_day = per_day
        self._clock = clock
        self._recent: dict[str, deque[float]] = defaultdict(deque)
        self._daily: dict[str, tuple[int, int]] = {}  # key -> (day_number, count)

    def check(self, key: str) -> None:
        """Record one generation for `key` or raise RateLimitExceeded."""
        now = self._clock()
        day = int(now // 86400)

        recent = self._recent[key]
        while recent and now - recent[0] >= self.window_seconds:
            recent.popleft()
        if len(recent) >= self.per_window:
            retry = max(1, int(self.window_seconds - (now - recent[0])))
            raise RateLimitExceeded("Too many requests. Please wait a moment and try again.", retry)

        stored_day, count = self._daily.get(key, (day, 0))
        if stored_day != day:
            count = 0
        if count >= self.per_day:
            retry = int((day + 1) * 86400 - now)
            raise RateLimitExceeded("Daily free limit reached. Please come back tomorrow.", retry)

        recent.append(now)
        self._daily[key] = (day, count + 1)
