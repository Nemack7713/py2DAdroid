from __future__ import annotations

from dataclasses import dataclass, replace

from .defaults import DEFAULT_MAX_TOKENS
from .tokenizer import render_prompt


class UpstreamError(Exception):
    """A backend failed. `status` decides whether the router retries elsewhere."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ChatRequest:
    model: str
    messages: list
    max_tokens: int = DEFAULT_MAX_TOKENS
    temperature: float | None = None

    def prompt(self) -> str:
        return render_prompt(self.messages)

    def with_model(self, model: str) -> "ChatRequest":
        return replace(self, model=model)


@dataclass
class Completion:
    content: str
    prompt_tokens: int
    completion_tokens: int
    cached_tokens: int = 0
    ttft_ms: float | None = None  # simulated by mock replicas; None for real backends


@dataclass(frozen=True)
class PodState:
    id: str
    queue_depth: int
    kv_util: float  # 0..1 fraction of KV cache in use (0.0 when unknown)
    ready: bool = True
