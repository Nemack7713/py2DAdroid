"""Docs -> router: the documentation becomes a long, byte-stable prompt prefix.

Every /v1/docs/ask request starts with the same system message (instructions +
the full docs) and only the question changes. That is the workload prefix-cache
routing is built for, and the router's warm-up keeps it resident."""

from __future__ import annotations

from pathlib import Path

from .mock_llm import DOC_MARKER

SYSTEM_PREFIX = (
    "You are the DocRoute documentation assistant. Answer only from the documentation below. "
    "If the documentation does not cover the question, say so. Name the page you used."
)


class DocsContext:
    def __init__(self, docs_dir: str | Path):
        self.dir = Path(docs_dir)

    def _read(self, name: str) -> str | None:
        p = self.dir / name
        return p.read_text(encoding="utf-8") if p.is_file() else None

    def llms(self) -> str | None:
        return self._read("llms.txt")

    def full(self) -> str | None:
        return self._read("llms-full.txt")

    def messages(self, question: str) -> list | None:
        full = self.full()
        if full is None:
            return None
        # Stable content first, nothing per-request (no ids, no timestamps) before the question.
        return [
            {"role": "system", "content": f"{SYSTEM_PREFIX}\n\n{DOC_MARKER}{full}"},
            {"role": "user", "content": question},
        ]
