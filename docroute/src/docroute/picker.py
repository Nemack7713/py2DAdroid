"""Endpoint-picker style scoring: each scorer grades every pod 0..1, grades are
multiplied by weights and summed, highest total wins. Same vocabulary as the
Gateway API Inference Extension's queue / kv-cache-utilization / prefix-cache
scorers, so this picker can be swapped for an EPP later."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Protocol

from .defaults import SCORER_WEIGHTS
from .prefix_index import PrefixIndex
from .types import PodState


@dataclass
class Decision:
    pod_id: str
    score: float
    scores: dict[str, dict[str, float]] = field(default_factory=dict)  # pod -> scorer -> grade
    matched_chunks: int = 0
    total_chunks: int = 0
    fail_open: bool = False


class Scorer(Protocol):
    name: str

    def score(self, hashes: list[str], pods: list[PodState]) -> dict[str, float]: ...


class QueueScorer:
    name = "queue"

    def score(self, hashes, pods):
        qs = [p.queue_depth for p in pods]
        lo, hi = min(qs), max(qs)
        if hi == lo:
            return {p.id: 1.0 for p in pods}
        return {p.id: (hi - p.queue_depth) / (hi - lo) for p in pods}


class KVUtilScorer:
    name = "kv"

    def score(self, hashes, pods):
        return {p.id: max(0.0, 1.0 - p.kv_util) for p in pods}


class PrefixScorer:
    name = "prefix"

    def __init__(self, index: PrefixIndex):
        self.index = index

    def match(self, pod_id: str, hashes: list[str]) -> int:
        return self.index.match(pod_id, hashes)

    def score(self, hashes, pods):
        if not hashes:
            return {p.id: 0.0 for p in pods}
        return {p.id: self.index.match(p.id, hashes) / len(hashes) for p in pods}


class Picker:
    """Weighted prefix-aware picker (the default policy)."""

    def __init__(self, index: PrefixIndex | None = None, weights: dict[str, float] | None = None):
        self.index = index or PrefixIndex()
        self.weights = dict(weights or SCORER_WEIGHTS)
        self.scorers: list[Scorer] = [QueueScorer(), KVUtilScorer(), PrefixScorer(self.index)]

    def evaluate(self, hashes: list[str], pods: list[PodState]) -> Decision:
        """Pure: score without recording anything."""
        try:
            per_scorer = {s.name: s.score(hashes, pods) for s in self.scorers}
            table: dict[str, dict[str, float]] = {}
            totals: dict[str, float] = {}
            for p in pods:
                row = {n: per_scorer[n][p.id] for n in per_scorer}
                table[p.id] = row
                totals[p.id] = sum(self.weights.get(n, 1.0) * g for n, g in row.items())
            qd = {p.id: p.queue_depth for p in pods}
            order = {p.id: i for i, p in enumerate(pods)}
            best = max(pods, key=lambda p: (totals[p.id], -qd[p.id], -order[p.id]))
            return Decision(
                pod_id=best.id,
                score=totals[best.id],
                scores={pid: {**row, "total": totals[pid]} for pid, row in table.items()},
                matched_chunks=self.index.match(best.id, hashes),
                total_chunks=len(hashes),
            )
        except Exception:  # FailOpen: never fail a request because scoring broke
            best = min(pods, key=lambda p: (p.queue_depth, p.id))
            return Decision(best.id, 0.0, total_chunks=len(hashes), fail_open=True)

    def pick(self, hashes: list[str], pods: list[PodState]) -> Decision:
        d = self.evaluate(hashes, pods)
        if not d.fail_open:
            self.index.record(d.pod_id, hashes)
        return d


# ---- baselines, used by the benchmark and selectable per group in config ----

class _Baseline:
    index: PrefixIndex

    def __init__(self):
        self.index = PrefixIndex()

    def _decision(self, pod: PodState, hashes: list[str]) -> Decision:
        return Decision(pod.id, 0.0, total_chunks=len(hashes))

    def evaluate(self, hashes, pods):
        return self._decision(self._choose(pods, advance=False), hashes)

    def pick(self, hashes, pods):
        return self._decision(self._choose(pods, advance=True), hashes)


class RoundRobinPicker(_Baseline):
    def __init__(self):
        super().__init__()
        self._n = 0

    def _choose(self, pods, advance):
        pod = pods[self._n % len(pods)]
        if advance:
            self._n += 1
        return pod


class RandomPicker(_Baseline):
    def __init__(self, seed: int = 0):
        super().__init__()
        self._rng = random.Random(seed)

    def _choose(self, pods, advance):
        return self._rng.choice(pods) if advance else pods[0]


class LeastQueuePicker(_Baseline):
    def _choose(self, pods, advance):
        return min(pods, key=lambda p: (p.queue_depth, p.id))


POLICIES = {
    "prefix_aware": Picker,
    "round_robin": RoundRobinPicker,
    "random": RandomPicker,
    "least_queue": LeastQueuePicker,
}
