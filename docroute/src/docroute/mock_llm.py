"""A deterministic stand-in for a model, so the whole stack (and the docs QA
evals) run offline. When the system prompt carries documentation it answers by
keyword retrieval; otherwise it echoes. Point config at llama.cpp/vLLM for real
answers."""

from __future__ import annotations

import math
import re

DOC_MARKER = "# Documentation\n"
_STOP = set(
    "what which when where does this that with from have your into about after before "
    "then them they will would should could there their how the and for are is it to of in on a an "
    "do i my can use".split()
)
_WORD = re.compile(r"[a-z0-9_./-]{3,}")


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)]
    return w


def _words(text: str) -> set[str]:
    return {_stem(w) for w in _WORD.findall(text.lower()) if w not in _STOP}


def _sections(doc: str):
    page = "unknown"
    heading = ""
    body: list[str] = []
    for line in doc.splitlines():
        m = re.match(r"<!-- page: (.+?) -->", line)
        if m:
            if body:
                yield page, heading, "\n".join(body)
            page, heading, body = m.group(1), "", []
            continue
        if re.match(r"#{1,3} ", line):
            if body:
                yield page, heading, "\n".join(body)
            heading, body = line, [line]
        else:
            body.append(line)
    if body:
        yield page, heading, "\n".join(body)


def mock_answer(messages: list) -> str:
    system = next((m["content"] for m in messages if m["role"] == "system"), "")
    question = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    if DOC_MARKER not in system:
        return f"[mock] You said: {question[:80]}"
    doc = system.split(DOC_MARKER, 1)[1]
    q = _words(question)
    secs = [(page, body, _words(body), _words(heading)) for page, heading, body in _sections(doc)]
    df: dict[str, int] = {}
    for _, _, ws, _ in secs:
        for w in ws:
            df[w] = df.get(w, 0) + 1
    idf = lambda w: math.log(1 + len(secs) / df.get(w, 1))
    ranked = []
    for page, body, ws, hs in secs:
        score = (sum(idf(w) for w in q & ws) + sum(idf(w) for w in q & hs)) / (1 + 0.1 * math.log(1 + len(ws)))
        if score > 0:
            ranked.append((score, page, body))
    if not ranked:
        return "The documentation does not cover that."
    ranked.sort(key=lambda t: -t[0])
    return "\n\n---\n\n".join(f"{body.strip()[:600]}\n\n(source: {page})" for _, page, body in ranked[:2])
