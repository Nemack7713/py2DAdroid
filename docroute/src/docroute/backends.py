from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.request
from collections import OrderedDict
from typing import Protocol

from .defaults import CHUNK_TOKENS
from .mock_llm import mock_answer
from .tokenizer import chunk_hashes, count_tokens
from .types import ChatRequest, Completion, PodState, UpstreamError


class Replica(Protocol):
    id: str

    def state(self) -> PodState: ...

    async def complete(self, req: ChatRequest) -> Completion: ...


class MockReplica:
    """Simulates one vLLM pod: a private prefix cache with leaf-first LRU
    eviction, and a latency model where only UNCACHED prompt tokens cost
    prefill time. Its cache is independent of the router's index, so the
    benchmark measures reality, not the router's belief."""

    def __init__(
        self,
        id: str,
        *,
        cache_chunks: int = 4096,
        chunk_tokens: int = CHUNK_TOKENS,
        base_ms: float = 25.0,
        prefill_ms_per_token: float = 0.9,
        queue_penalty_ms: float = 40.0,
        sleep_scale: float = 0.0,
    ):
        self.id = id
        self.ready = True
        self.inflight = 0
        self.cache_chunks = cache_chunks
        self.chunk_tokens = chunk_tokens
        self.base_ms = base_ms
        self.prefill_ms = prefill_ms_per_token
        self.queue_penalty_ms = queue_penalty_ms
        self.sleep_scale = sleep_scale
        self._cache: OrderedDict[str, None] = OrderedDict()

    def state(self) -> PodState:
        return PodState(self.id, self.inflight, len(self._cache) / self.cache_chunks, self.ready)

    async def complete(self, req: ChatRequest) -> Completion:
        if not self.ready:
            raise UpstreamError(503, "pod_not_ready", f"{self.id} is not ready")
        prompt = req.prompt()
        hashes = chunk_hashes(prompt, self.chunk_tokens)
        ptoks = count_tokens(prompt)
        hit = 0
        for h in hashes:
            if h in self._cache:
                hit += 1
            else:
                break
        cached = min(hit * self.chunk_tokens, ptoks)
        for h in reversed(hashes):
            self._cache[h] = None
            self._cache.move_to_end(h)
        while len(self._cache) > self.cache_chunks:
            self._cache.popitem(last=False)
        ttft = self.base_ms + (ptoks - cached) * self.prefill_ms + self.inflight * self.queue_penalty_ms
        content = mock_answer(req.messages)
        self.inflight += 1
        try:
            await asyncio.sleep(ttft * self.sleep_scale / 1000.0)
        finally:
            self.inflight -= 1
        return Completion(content, ptoks, count_tokens(content), cached, round(ttft, 2))


class OpenAICompatReplica:
    """One real OpenAI-compatible endpoint: llama.cpp llama-server, vLLM, OpenRouter...

    Router-side counters only: queue depth is this process's in-flight count and
    KV utilisation is reported as 0.0 (not scraped). Affinity still works because
    the prefix index lives in the router.
    """

    def __init__(self, id: str, base_url: str, api_key_env: str | None = None, timeout_s: float = 120.0, extra_body: dict | None = None):
        self.id = id
        self.base_url = base_url.rstrip("/")
        self.api_key_env = api_key_env
        self.timeout_s = timeout_s
        self.extra_body = dict(extra_body or {})  # backend-specific fields, e.g. a reasoning-effort control
        self.inflight = 0

    def state(self) -> PodState:
        return PodState(self.id, self.inflight, 0.0, True)

    def _post(self, payload: dict) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key_env:
            key = os.environ.get(self.api_key_env, "")
            if not key:
                raise UpstreamError(502, "missing_api_key", f"environment variable {self.api_key_env} is not set")
            headers["Authorization"] = f"Bearer {key}"
        r = urllib.request.Request(
            f"{self.base_url}/chat/completions", json.dumps(payload).encode(), headers, method="POST"
        )
        try:
            with urllib.request.urlopen(r, timeout=self.timeout_s) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            raise UpstreamError(e.code, "upstream_http", f"{self.id} answered HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise UpstreamError(504, "upstream_unreachable", f"{self.id} unreachable: {e}") from e

    async def complete(self, req: ChatRequest) -> Completion:
        payload = {"model": req.model, "messages": req.messages, "max_tokens": req.max_tokens, "stream": False}
        if req.temperature is not None:
            payload["temperature"] = req.temperature
        payload.update(self.extra_body)
        self.inflight += 1
        try:
            data = await asyncio.to_thread(self._post, payload)
        finally:
            self.inflight -= 1
        try:
            msg = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise UpstreamError(502, "bad_upstream_payload", f"{self.id} returned an unexpected body") from e
        usage = data.get("usage") or {}
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
        return Completion(msg, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), cached, None)
