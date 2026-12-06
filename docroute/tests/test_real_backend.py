"""Exercises OpenAICompatReplica over real HTTP sockets against a local fake
OpenAI-compatible server. This proves the wire handling (payload, auth header,
usage parsing, status mapping, fallback). It is NOT a test against llama.cpp, vLLM
or OpenRouter themselves."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from docroute.backends import OpenAICompatReplica
from docroute.fallback import Group, ModelRoute
from docroute.picker import Picker
from docroute.types import ChatRequest, UpstreamError

from helpers import Clock, nosleep, run


class Fake:
    def __init__(self, status=200):
        self.status, self.seen = status, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                if outer.status == 200:
                    out = {"choices": [{"message": {"role": "assistant", "content": f"echo:{body['model']}"}}],
                           "usage": {"prompt_tokens": 40, "completion_tokens": 3, "prompt_tokens_details": {"cached_tokens": 32}}}
                else:
                    out = {"error": "boom"}
                self.wfile.write(json.dumps(out).encode())

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}/v1"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()


@pytest.fixture
def fake():
    f = Fake()
    yield f
    f.close()


REQ = ChatRequest("m", [{"role": "user", "content": "hi"}], max_tokens=5)


def test_success_parses_content_usage_and_sends_auth(fake, monkeypatch):
    monkeypatch.setenv("TEST_KEY", "sekret")
    c = run(OpenAICompatReplica("r", fake.url, "TEST_KEY").complete(REQ))
    assert c.content == "echo:m" and (c.prompt_tokens, c.cached_tokens) == (40, 32)
    seen = fake.seen[0]
    assert seen["path"] == "/v1/chat/completions" and seen["auth"] == "Bearer sekret"
    assert seen["body"]["stream"] is False and seen["body"]["max_tokens"] == 5


def test_missing_key_is_a_clear_non_retryable_error(fake, monkeypatch):
    monkeypatch.delenv("TEST_KEY", raising=False)
    with pytest.raises(UpstreamError) as e:
        run(OpenAICompatReplica("r", fake.url, "TEST_KEY").complete(REQ))
    assert e.value.status == 502 and "TEST_KEY" in e.value.message and not fake.seen


def test_unreachable_maps_to_504():
    with pytest.raises(UpstreamError) as e:
        run(OpenAICompatReplica("r", "http://127.0.0.1:1/v1", timeout_s=2).complete(REQ))
    assert e.value.status == 504


def test_local_429_falls_back_to_second_group_with_model_rewrite(fake):
    busy, cloud = Fake(status=429), Fake()
    try:
        clock = Clock()
        route = ModelRoute(
            "m",
            [Group("local", [OpenAICompatReplica("local-0", busy.url)], Picker()),
             Group("cloud", [OpenAICompatReplica("cloud-0", cloud.url)], Picker(), rewrite_model="cloud/slug")],
            clock=clock, sleep=nosleep,
        )
        d = run(route.dispatch(REQ))
        assert (d.group, d.attempts, d.completion.content) == ("cloud", 2, "echo:cloud/slug")
        assert route.groups[0].is_evicted(clock())
        d2 = run(route.dispatch(REQ))  # local skipped while evicted: busy server not hit again
        assert d2.group == "cloud" and len(busy.seen) == 1
    finally:
        busy.close(); cloud.close()


def test_upstream_400_is_not_retried():
    bad, other = Fake(status=400), Fake()
    try:
        route = ModelRoute(
            "m",
            [Group("a", [OpenAICompatReplica("a-0", bad.url)], Picker()), Group("b", [OpenAICompatReplica("b-0", other.url)], Picker())],
            clock=Clock(), sleep=nosleep,
        )
        with pytest.raises(UpstreamError) as e:
            run(route.dispatch(REQ))
        assert e.value.status == 400 and not other.seen
    finally:
        bad.close(); other.close()


def test_extra_body_is_merged_into_the_payload(fake):
    run(OpenAICompatReplica("r", fake.url, extra_body={"reasoning_effort": "low"}).complete(REQ))
    assert fake.seen[0]["body"]["reasoning_effort"] == "low" and fake.seen[0]["body"]["model"] == "m"
