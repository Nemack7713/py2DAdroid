from __future__ import annotations

import math
import time


class RateLimiter:
    """Token bucket per (client, endpoint): capacity = limit, refilled continuously."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._b: dict[tuple, tuple[float, float]] = {}

    def check(self, client: str, endpoint: str, limit_per_min: int):
        now = self.clock()
        tokens, last = self._b.get((client, endpoint), (float(limit_per_min), now))
        tokens = min(float(limit_per_min), tokens + (now - last) * limit_per_min / 60.0)
        if tokens >= 1.0:
            self._b[(client, endpoint)] = (tokens - 1.0, now)
            return True, int(tokens - 1.0), 0
        self._b[(client, endpoint)] = (tokens, now)
        return False, 0, max(1, math.ceil((1.0 - tokens) * 60.0 / limit_per_min))
