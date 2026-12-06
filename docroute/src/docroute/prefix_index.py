from __future__ import annotations

from collections import OrderedDict


class PrefixIndex:
    """Router-side guess of which pod holds which prompt chunks.

    Like the Endpoint Picker's in-memory index: best-effort, lost on restart,
    and blind to traffic that bypasses the router.
    """

    def __init__(self, capacity_chunks: int = 8192):
        self.capacity = capacity_chunks
        self._pods: dict[str, OrderedDict[str, None]] = {}

    def record(self, pod_id: str, hashes: list[str]) -> None:
        d = self._pods.setdefault(pod_id, OrderedDict())
        # Insert the tail first so the LEADING chunks are the most recent.
        # Eviction then trims tails first and keeps usable prefixes (leaf-first).
        for h in reversed(hashes):
            d[h] = None
            d.move_to_end(h)
        while len(d) > self.capacity:
            d.popitem(last=False)

    def match(self, pod_id: str, hashes: list[str]) -> int:
        d = self._pods.get(pod_id)
        if not d:
            return 0
        n = 0
        for h in hashes:
            if h in d:
                n += 1
            else:
                break
        return n

    def clear(self, pod_id: str | None = None) -> None:
        if pod_id is None:
            self._pods.clear()
        else:
            self._pods.pop(pod_id, None)
