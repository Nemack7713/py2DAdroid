from pathlib import Path

import pytest

from docroute import spec
from docroute.backends import MockReplica
from docroute.config import Config, load_config
from docroute.fallback import Group, ModelRoute
from docroute.gateway import GatewayState, build_app
from docroute.picker import Picker
from docroute.types import UpstreamError

from helpers import Clock, call, make_route, nosleep, run, shape_matches

DOCS = Path(__file__).resolve().parents[1] / "docs-site"
BODY = {"model": "m", "messages": [{"role": "user", "content": "hello there"}]}


def gw(route=None, keys=None, limits=None, clock=None, docs=True):
    cfg = Config(docs_model="m", docs_dir=str(DOCS if docs else "/nonexistent"), api_keys=keys or [])
    clock = clock or Clock()
    state = GatewayState(cfg, routes={"m": route or make_route(clock=clock)}, clock=clock, rate_limits=limits)
    return state, build_app(state)


def test_chat_success_headers_and_shape():
    state, app = gw()
    r = run(call(app, "POST", "/v1/chat/completions", BODY))
    assert r.status == 200
    assert {"x-docroute-group", "x-docroute-pod", "x-docroute-prefix-match", "x-docroute-attempts"} <= set(r.headers)
    assert r.json()["choices"][0]["message"]["role"] == "assistant"
    r2 = run(call(app, "POST", "/v1/chat/completions", BODY))
    matched, total = map(int, r2.headers["x-docroute-prefix-match"].split("/"))
    assert total >= 0 and matched <= total


@pytest.mark.parametrize(
    "body, raw",
    [
        ({"messages": BODY["messages"]}, None),
        ({"model": "m", "messages": []}, None),
        ({"model": "m", "messages": [{"role": "robot", "content": "x"}]}, None),
        ({**BODY, "stream": True}, None),
        ({**BODY, "max_tokens": 0}, None),
        (None, b"{not json"),
    ],
)
def test_invalid_requests_return_documented_400(body, raw):
    _, app = gw()
    r = run(call(app, "POST", "/v1/chat/completions", body, raw=raw))
    assert r.status == 400 and r.json()["error"]["code"] == "invalid_request"


def test_unknown_model_404():
    _, app = gw()
    r = run(call(app, "POST", "/v1/chat/completions", {**BODY, "model": "nope"}))
    assert (r.status, r.json()["error"]["code"]) == (404, "model_not_found")


def test_auth_required_only_when_keys_configured_and_only_on_protected_endpoints():
    _, app = gw(keys=["k1"])
    assert run(call(app, "GET", "/v1/models")).status == 401
    assert run(call(app, "GET", "/v1/models", headers={"Authorization": "Bearer wrong"})).status == 401
    assert run(call(app, "GET", "/v1/models", headers={"Authorization": "Bearer k1"})).status == 200
    assert run(call(app, "GET", "/healthz")).status == 200  # documented as no-auth
    _, open_app = gw()
    assert run(call(open_app, "GET", "/v1/models")).status == 200


def test_rate_limit_429_with_retry_after_and_refill():
    clock = Clock()
    _, app = gw(limits={"chat_completions": 2}, clock=clock)
    codes = [run(call(app, "POST", "/v1/chat/completions", BODY)).status for _ in range(3)]
    assert codes == [200, 200, 429]
    r = run(call(app, "POST", "/v1/chat/completions", BODY))
    assert r.json()["error"]["code"] == "rate_limited" and int(r.headers["retry-after"]) >= 1
    clock.advance(31)
    assert run(call(app, "POST", "/v1/chat/completions", BODY)).status == 200


def test_no_capacity_503_has_retry_after():
    clock = Clock()
    route = make_route(clock=clock)
    for g in route.groups:
        for p in g.pods:
            p.ready = False
    _, app = gw(route=route, clock=clock)
    r = run(call(app, "POST", "/v1/chat/completions", BODY))
    assert (r.status, r.json()["error"]["code"]) == (503, "no_capacity")
    assert int(r.headers["retry-after"]) == 15


def test_non_retryable_backend_failure_is_502():
    route = make_route(cloud=0)

    async def bad(req):
        raise UpstreamError(401, "upstream_http", "bad key")

    for p in route.groups[0].pods:
        p.complete = bad
    _, app = gw(route=route)
    r = run(call(app, "POST", "/v1/chat/completions", BODY))
    assert (r.status, r.json()["error"]["code"]) == (502, "upstream_error")


def test_silent_fallback_is_visible_in_headers_and_metrics():
    clock = Clock()
    route = make_route(clock=clock)
    for p in route.groups[0].pods:
        p.ready = False
    state, app = gw(route=route, clock=clock)
    r = run(call(app, "POST", "/v1/chat/completions", BODY))
    assert r.status == 200 and r.headers["x-docroute-group"] == "cloud" and r.headers["x-docroute-attempts"] == "2"
    assert 'docroute_fallbacks_total{model="m"} 1' in run(call(app, "GET", "/metrics")).text


def test_explain_has_no_side_effects():
    state, app = gw()
    before = [g.picker.index.match("local-0", ["x"]) for g in state.routes["m"].groups]
    r = run(call(app, "POST", "/v1/routing/explain", BODY))
    assert r.status == 200 and r.json()["groups"][0]["chosen"] in ("local-0", "local-1")
    assert all(p.state().queue_depth == 0 for g in state.routes["m"].groups for p in g.pods)
    assert all(len(g.picker.index._pods) == 0 for g in state.routes["m"].groups)
    assert before == [0, 0]


def test_health_and_models():
    _, app = gw()
    h = run(call(app, "GET", "/healthz")).json()
    assert h["models"]["m"]["groups"][0] == {"name": "local", "ready_pods": 2, "total_pods": 2, "evicted": False}
    assert run(call(app, "GET", "/v1/models")).json()["data"][0]["groups"] == ["local", "cloud"]


def test_docs_ask_uses_shared_prefix_and_gets_warm():
    state, app = gw()
    assert run(state.warm()) == 3  # 2 local + 1 cloud replica
    r = run(call(app, "POST", "/v1/docs/ask", {"question": "How do I get an API key?"}))
    assert r.status == 200 and "DOCROUTE_API_KEYS" in r.json()["answer"]
    assert r.json()["usage"]["cached_tokens"] > 0.8 * r.json()["usage"]["prompt_tokens"]
    matched, total = map(int, r.json()["routing"]["prefix_match"].split("/"))
    assert matched / total > 0.8


def test_docs_endpoints_404_when_site_missing():
    _, app = gw(docs=False)
    for path in ("/llms.txt", "/llms-full.txt"):
        r = run(call(app, "GET", path))
        assert (r.status, r.json()["error"]["code"]) == (404, "docs_unavailable")
    r = run(call(app, "POST", "/v1/docs/ask", {"question": "x"}))
    assert r.status == 404


def test_handlers_and_spec_cannot_drift():
    state, app = gw()
    paths = {(m, r.path) for r in app.routes for m in r.methods if m != "HEAD"}
    assert paths == {(e.method, e.path) for e in spec.ENDPOINTS}


# --------------------------------------------------------------------------
# Contract tests: every documented request example is executed against the real
# gateway and the documented success response must be a structural subset of
# the real one. This is what "docs match the product" means here.
@pytest.mark.parametrize("ep", spec.ENDPOINTS, ids=lambda e: e.id)
def test_documented_examples_match_real_behaviour(ep):
    state = GatewayState(load_config())
    app = build_app(state)
    ok = next(r for r in ep.responses if r.status == 200)
    r = run(call(app, ep.method, ep.path, ep.request_example))
    assert r.status == 200, r.text[:200]
    if ep.content_type == "application/json":
        shape_matches(ok.example, r.json())
    else:
        assert r.headers["content-type"].startswith("text/plain") and r.text
    for resp in ep.responses:  # every documented error code must be a real, catalogued code
        if resp.error_code:
            assert resp.status == next(e.status for e in spec.ERRORS if e.code == resp.error_code)
