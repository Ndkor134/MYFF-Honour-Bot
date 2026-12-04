import hmac
import time
from threading import Lock
from pathlib import Path


class RateLimiter:
    """Small in-memory per-user cooldown. Resets when the service restarts."""
    def __init__(self, cooldown_seconds=15):
        self.cooldown = max(1, cooldown_seconds)
        self._last = {}
        self._lock = Lock()

    def allow(self, user_id):
        now = time.monotonic()
        with self._lock:
            previous = self._last.get(user_id, 0)
            if now - previous < self.cooldown:
                return False
            self._last[user_id] = now
            # Bound memory use in a long-running public bot.
            if len(self._last) > 10000:
                cutoff = now - self.cooldown * 4
                self._last = {k: v for k, v in self._last.items() if v >= cutoff}
            return True


def valid_webhook_secret(received, expected):
    return bool(received and expected) and hmac.compare_digest(received, expected)


def safe_unlink(path):
    if not path:
        return
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass
