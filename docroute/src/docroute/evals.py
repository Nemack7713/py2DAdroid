"""Docs QA eval: ask realistic user questions through the gateway and check each
answer contains the expected fact. A failure means the docs do not state that
fact clearly enough (or the model is weak)."""

from __future__ import annotations

import json
from pathlib import Path

from .gateway import GatewayState
from .types import ChatRequest

DEFAULT_QUESTIONS = Path(__file__).resolve().parents[2] / "evals" / "questions.json"


async def run_evals(state: GatewayState, questions_path: str | Path = DEFAULT_QUESTIONS) -> dict:
    questions = json.loads(Path(questions_path).read_text())
    model = state.cfg.docs_model or next(iter(state.routes))
    results, matched, total = [], 0, 0
    for item in questions:
        msgs = state.docs.messages(item["q"])
        if msgs is None:
            raise RuntimeError("docs site not built; run `python -m docroute docs build`")
        d = await state.dispatch(ChatRequest(model, msgs))
        answer = d.completion.content
        ok = any(x.lower() in answer.lower() for x in item["expect_any"])
        matched += d.decision.matched_chunks
        total += d.decision.total_chunks
        results.append({"q": item["q"], "ok": ok, "group": d.group, "pod": d.pod, "answer": answer[:160]})
    passed = sum(r["ok"] for r in results)
    return {
        "passed": passed,
        "total": len(results),
        "prefix_match_overall": round(matched / total, 3) if total else 0.0,
        "results": results,
    }
