"""Priority-group routing with health eviction and retry.

Group 1 is usually your own GPUs; group 2 a cloud API. A retryable failure from
a group evicts it for a while and replays the request on the next group."""

from __future__ import annotations

import asyncio
import math
import time
from dataclasses import dataclass, field

from .defaults import CHUNK_TOKENS, EVICT_BASE_S, EVICT_MAX_S, RETRY_DELAY_S, RETRYABLE_STATUS
from .picker import Decision
from .tokenizer import chunk_hashes
from .types import ChatRequest, Completion, UpstreamError


class NoCapacity(Exception):
    def __init__(self, retry_after_s: int):
        super().__init__("every backend group is evicted or has no ready replicas")
        self.retry_after_s = retry_after_s


@dataclass
class Group:
    name: str
    pods: list
    picker: object
    rewrite_model: str | None = None
    evicted_until: float = 0.0
    failures: int = 0

    def is_evicted(self, now: float) -> bool:
        return now < self.evicted_until

    def pod(self, pod_id: str):
        return next(p for p in self.pods if p.id == pod_id)

    def ready_states(self):
        return [s for s in (p.state() for p in self.pods) if s.ready]


@dataclass
class Dispatched:
    completion: Completion
    group: str
    pod: str
    decision: Decision
    attempts: int = 1


@dataclass
class ModelRoute:
    name: str
    groups: list[Group]  # ordered by priority, first = preferred
    clock: object = time.monotonic
    sleep: object = asyncio.sleep
    evict_base: float = EVICT_BASE_S
    evict_max: float = EVICT_MAX_S
    retry_delay: float = RETRY_DELAY_S
    last_errors: list = field(default_factory=list)

    def seconds_until_recovery(self) -> int:
        now = self.clock()
        waits = [g.evicted_until - now for g in self.groups if g.is_evicted(now)]
        return max(1, math.ceil(min(waits))) if waits else 1

    def _evict(self, g: Group) -> None:
        g.failures += 1
        g.evicted_until = self.clock() + min(self.evict_base * 2 ** (g.failures - 1), self.evict_max)

    async def dispatch(self, req: ChatRequest) -> Dispatched:
        hashes = chunk_hashes(req.prompt(), CHUNK_TOKENS)
        attempts = 0
        for g in self.groups:
            if g.is_evicted(self.clock()):
                continue
            attempts += 1
            try:
                ready = g.ready_states()
                if not ready:
                    raise UpstreamError(503, "no_ready_pods", f"group {g.name} has no ready replicas")
                decision = g.picker.pick(hashes, ready)
                pod = g.pod(decision.pod_id)
                upstream = req.with_model(g.rewrite_model) if g.rewrite_model else req
                completion = await pod.complete(upstream)
            except UpstreamError as e:
                if e.status not in RETRYABLE_STATUS:
                    raise
                self._evict(g)
                await self.sleep(self.retry_delay)
                continue
            g.failures = 0
            return Dispatched(completion, g.name, pod.id, decision, attempts)
        raise NoCapacity(self.seconds_until_recovery())

    def explain(self, req: ChatRequest) -> dict:
        hashes = chunk_hashes(req.prompt(), CHUNK_TOKENS)
        now = self.clock()
        out = []
        for g in self.groups:
            row = {"name": g.name, "evicted": g.is_evicted(now), "chosen": None, "pods": []}
            ready = g.ready_states()
            if ready:
                d = g.picker.evaluate(hashes, ready)
                if not row["evicted"]:
                    row["chosen"] = d.pod_id
                for s in ready:
                    row["pods"].append(
                        {
                            "id": s.id,
                            "queue_depth": s.queue_depth,
                            "kv_util": round(s.kv_util, 4),
                            "prefix_match_chunks": g.picker.index.match(s.id, hashes),
                            "score": round(d.scores.get(s.id, {}).get("total", 0.0), 4),
                        }
                    )
            out.append(row)
        return {"model": self.name, "prompt_chunks": len(hashes), "groups": out}

    async def warm(self, messages: list) -> int:
        """Send one cheap request to every ready pod so a shared prefix (e.g. the
        docs) is resident before real traffic arrives. Returns pods warmed."""
        req = ChatRequest(self.name, messages, max_tokens=1)
        hashes = chunk_hashes(req.prompt(), CHUNK_TOKENS)
        n = 0
        for g in self.groups:
            for p in g.pods:
                if not p.state().ready:
                    continue
                try:
                    upstream = req.with_model(g.rewrite_model) if g.rewrite_model else req
                    await p.complete(upstream)
                    g.picker.index.record(p.id, hashes)
                    n += 1
                except UpstreamError:
                    continue
        return n
