"""Simulated benchmark: routing policies on multi-turn chat + docs-ask traffic.

Replicas are MockReplicas with their own prefix caches and a latency model in
which only UNCACHED prompt tokens cost prefill time. The router's belief (its
index) is never consulted for the result: hit ratios come from what each
replica's cache actually held. This simulates the mechanism; it is not a GPU
benchmark and says nothing about absolute latency on real hardware."""

from __future__ import annotations

import asyncio
import random
import statistics

from .backends import MockReplica
from .docgen.generate import build_pages
from .fallback import Group, ModelRoute
from .picker import POLICIES
from .types import ChatRequest

WORDS = "route cache prefix replica token queue model request latency gateway prompt chunk fallback score pod docs".split()
QUESTIONS = [
    "How long is a failing group skipped?", "What are the scorer weights?", "Which header names the group?",
    "How do I get an API key?", "What does Retry-After mean?", "Is streaming supported?",
    "What is the ask endpoint limit?", "Why is prefix match zero after restart?", "What is the max backoff?",
    "Is the models endpoint paginated?", "Which code means no capacity?", "How do I write cache friendly prompts?",
]


def _text(rng: random.Random, n: int) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(n))


async def _wave(route: ModelRoute, reqs: list[ChatRequest]):
    return await asyncio.gather(*(route.dispatch(r) for r in reqs))


async def run_policy(policy: str, *, pods=4, sessions=11, turns=6, ask=60, cache_chunks=900, seed=7, sleep_scale=0.001, isolate=False):
    rng = random.Random(seed)  # identical workload for every policy
    def mk(prefix, n):
        reps = [MockReplica(f"{prefix}{i}", cache_chunks=cache_chunks, sleep_scale=sleep_scale) for i in range(n)]
        return ModelRoute("bench", [Group("local", reps, POLICIES[policy]())], sleep=lambda s: asyncio.sleep(0))

    if isolate:  # same total replicas, split into a chat pool and a docs pool
        route, docs_route = mk("c", pods - pods // 2), mk("d", pods // 2)
    else:
        route = docs_route = mk("p", pods)
    out = {"chat": [], "docs": []}

    # Interleaved traffic: each round advances every chat session one turn (arrival order shuffled),
    # then a burst of docs-ask questions that all share one big system prefix. They compete for cache.
    hist = [[{"role": "system", "content": "You are a helpful assistant. " + _text(rng, 220)}] for _ in range(sessions)]
    docs = build_pages()["llms-full.txt"]
    sysmsg = {"role": "system", "content": "You answer from the docs.\n\n# Documentation\n" + docs}
    per_round = ask // turns
    for _ in range(turns):
        order = list(range(sessions))
        rng.shuffle(order)
        reqs = []
        for s in order:
            hist[s].append({"role": "user", "content": _text(rng, 30)})
            reqs.append(ChatRequest("bench", list(hist[s])))
        for s, d in zip(order, await _wave(route, reqs)):
            hist[s].append({"role": "assistant", "content": d.completion.content})
            out["chat"].append(d.completion)
        for i in range(0, per_round, 5):
            reqs = [ChatRequest("bench", [sysmsg, {"role": "user", "content": rng.choice(QUESTIONS)}]) for _ in range(min(5, per_round - i))]
            out["docs"] += [d.completion for d in await _wave(docs_route, reqs)]
    return out


def _summ(cs) -> dict:
    return {
        "hit": sum(c.cached_tokens for c in cs) / max(1, sum(c.prompt_tokens for c in cs)),
        "mean_ttft": statistics.fmean(c.ttft_ms for c in cs),
    }


async def run_bench(**kw) -> list[dict]:
    rows = []
    for policy in ("round_robin", "random", "least_queue", "prefix_aware"):
        res = await run_policy(policy, **kw)
        rows.append({"policy": policy, "chat": _summ(res["chat"]), "docs": _summ(res["docs"]), "all": _summ(res["chat"] + res["docs"])})
    return rows


def format_table(rows: list[dict]) -> str:
    head = "| policy | chat cache hit | chat mean TTFT ms | docs cache hit | docs mean TTFT ms |\n|---|---|---|---|---|\n"
    body = "\n".join(
        f"| {r['policy']} | {r['chat']['hit']:.1%} | {r['chat']['mean_ttft']:.0f} | {r['docs']['hit']:.1%} | {r['docs']['mean_ttft']:.0f} |"
        for r in rows
    )
    return head + body
