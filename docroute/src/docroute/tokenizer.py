"""Approximate tokenizer + chained chunk hashing.

This is NOT a model tokenizer. It only needs to be deterministic and
prefix-stable: if prompt B starts with prompt A, then A's chunk hashes are
a leading run of B's. Hashes are chained (each includes the previous), so
"pod holds chunk k" implies "pod holds chunks 0..k".
"""

from __future__ import annotations

import hashlib
import re

_TOKEN = re.compile(r"\w+|[^\w\s]", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text)


def count_tokens(text: str) -> int:
    return len(_TOKEN.findall(text))


def render_prompt(messages: list) -> str:
    return "\n".join(f"<{m['role']}>{m['content']}</{m['role']}>" for m in messages)


def chunk_hashes(text: str, chunk_tokens: int = 16) -> list[str]:
    toks = tokenize(text)
    out: list[str] = []
    prev = b""
    for i in range(0, len(toks) - chunk_tokens + 1, chunk_tokens):
        h = hashlib.blake2b(
            prev + " ".join(toks[i : i + chunk_tokens]).encode(), digest_size=8
        ).digest()
        out.append(h.hex())
        prev = h
    return out
