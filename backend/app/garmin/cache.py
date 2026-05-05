"""Tiny in-memory TTL cache. Used by live overnight reads; the bulk sync writes
to SQLite which is its own cache.
"""

from __future__ import annotations

import time
from typing import Any

_TODAY_TTL_S = 5 * 60


class TTLCache:
    def __init__(self, ttl_s: int = _TODAY_TTL_S) -> None:
        self.ttl = ttl_s
        self._store: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Any | None:
        item = self._store.get(key)
        if item is None:
            return None
        deadline, value = item
        if time.time() > deadline:
            self._store.pop(key, None)
            return None
        return value

    def put(self, key: str, value: Any) -> None:
        self._store[key] = (time.time() + self.ttl, value)
