import asyncio
from pathlib import Path

from docroute import defaults, spec
from docroute.bench import run_policy
from docroute.config import load_config
from docroute.docgen.drift import check_site, lint_pages
from docroute.docgen.generate import build_pages
from docroute.evals import run_evals
from docroute.gateway import GatewayState
from docroute.metrics import parse_observed_errors

from helpers import run

SITE = Path(__file__).resolve().parents[1] / "docs-site"


def test_generation_is_deterministic():
    assert build_pages() == build_pages()


def test_committed_docs_match_the_code():
    assert check_site(SITE) == []  # if this fails: python -m docroute docs build, review the diff


def test_lint_catches_structural_damage():
    pages = build_pages()
    page = "reference/endpoints/chat_completions.md"
    broken = {**pages, page: pages[page].replace("## Request examples", "## Examples")}
    assert any("Request examples" in p for p in lint_pages(broken))
    broken = {**pages, "reference/errors.md": pages["reference/errors.md"].replace("`no_capacity`", "")}
    assert any("no_capacity" in p for p in lint_pages(broken))
    broken = {**pages, "quickstart.md": pages["quickstart.md"] + "\n[x](reference/nope.md)"}
    assert any("dead link" in p for p in lint_pages(broken))


def test_drift_check_detects_a_stale_site(tmp_path):
    import shutil

    shutil.copytree(SITE, tmp_path / "s")
    (tmp_path / "s" / "quickstart.md").write_text("# stale\n")
    (tmp_path / "s" / "leftover.md").write_text("# orphan\n")
    problems = check_site(tmp_path / "s")
    assert any("quickstart.md" in p and "drifted" in p for p in problems)
    assert any("leftover.md" in p and "stale file" in p for p in problems)


def test_numbers_in_docs_come_from_the_code():
    pages = build_pages()
    fb = pages["guides/fallback.md"]
    assert f"{defaults.EVICT_BASE_S:g} seconds" in fb and f"{defaults.EVICT_MAX_S:g} seconds" in fb
    rl = pages["reference/rate-limits.md"]
    for e in spec.ENDPOINTS:
        if e.rate_limit_per_min:
            assert f"| `{e.method} {e.path}` | {e.rate_limit_per_min} |" in rl


def test_every_endpoint_page_has_three_languages():
    for e in spec.ENDPOINTS:
        t = build_pages()[f"reference/endpoints/{e.id}.md"]
        assert "```bash" in t and "```python" in t and "```javascript" in t


def test_llms_files_for_agents():
    pages = build_pages()
    assert pages["llms.txt"].startswith("# DocRoute\n\n> ")
    assert pages["llms-full.txt"].count("<!-- page: ") == 6 + 5 + len(spec.ENDPOINTS)


def test_observed_errors_flow_back_into_docs():
    text = 'docroute_errors_total{code="rate_limited"} 7\ndocroute_errors_total{code="mystery"} 2\n'
    observed = parse_observed_errors(text)
    assert observed == {"rate_limited": 7, "mystery": 2}
    page = build_pages(observed)["reference/errors.md"]
    assert "Observed in your deployment" in page and "undocumented!" in page


def test_docs_qa_eval_passes():
    res = run(run_evals(GatewayState(load_config())))
    failed = [r["q"] for r in res["results"] if not r["ok"]]
    assert not failed, failed
    assert res["prefix_match_overall"] > 0.8  # the shared docs prefix is being reused


def test_bench_prefix_aware_beats_baselines_on_multi_turn_chat():
    kw = dict(sessions=8, turns=4, ask=8, sleep_scale=0.0005)
    hit = {}
    for pol in ("round_robin", "prefix_aware"):
        res = run(run_policy(pol, **kw))
        hit[pol] = sum(c.cached_tokens for c in res["chat"]) / sum(c.prompt_tokens for c in res["chat"])
    assert hit["prefix_aware"] > hit["round_robin"] + 0.15


def test_isolating_docs_pool_protects_chat_cache_under_pressure():
    kw = dict(sessions=8, turns=4, ask=16, cache_chunks=600, sleep_scale=0.0005)
    def chat_hit(isolate):
        res = run(run_policy("prefix_aware", isolate=isolate, **kw))
        return sum(c.cached_tokens for c in res["chat"]) / sum(c.prompt_tokens for c in res["chat"])
    assert chat_hit(True) > chat_hit(False) + 0.3
