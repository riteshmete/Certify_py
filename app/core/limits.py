"""Limits how much visitors can make at once, and how often they can use the parts that
cost AI quota or a lot of work.

Counts are kept in memory, so restarting the app resets them.
"""

import threading
import time
from collections import defaultdict, deque

# One batch is made in memory while the visitor waits, so it can't be too big.
MAX_PEOPLE = 200
MAX_TEMPLATE_MB = 10  # script.js checks the template's limits too
MAX_TEMPLATE_PIXELS = 2500  # the longest side; prints well on A4

MINUTE = 60
DAY = 24 * 60 * 60


class Limit:
    def __init__(self, per_minute: int, per_day: int, everyone_per_day: int):
        self.per_minute = per_minute
        self.per_day = per_day
        self.everyone_per_day = everyone_per_day
        self.uses: dict[str, deque[float]] = defaultdict(deque)  # visitor: when they used it today
        self.lock = threading.Lock()

    def check(self, visitor: str) -> str | None:
        """Count one use. If it is too many, don't count it and return "minute" or "day"."""
        now = time.time()
        with self.lock:
            for other in list(self.uses):
                times = self.uses[other]
                while times and times[0] < now - DAY:
                    times.popleft()
                if not times:
                    del self.uses[other]

            times = self.uses[visitor]
            if len(times) >= self.per_day or sum(map(len, self.uses.values())) >= self.everyone_per_day:
                return "day"
            if sum(used > now - MINUTE for used in times) >= self.per_minute:
                return "minute"
            times.append(now)
            return None

    def reset(self) -> None:
        self.uses.clear()


# Change these to suit your Gemini and Groq plans.
detect_limit = Limit(per_minute=5, per_day=30, everyone_per_day=200)
groq_limit = Limit(per_minute=10, per_day=100, everyone_per_day=800)
generate_limit = Limit(per_minute=10, per_day=200, everyone_per_day=5000)
