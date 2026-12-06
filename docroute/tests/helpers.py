import asyncio
import json
from dataclasses import dataclass

from docroute.backends import MockReplica
from docroute.fallback import Group, ModelRoute
from docroute.picker import Picker


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += s


async def nosleep(_s):
    return None


def run(coro):
    return asyncio.run(coro)


@dataclass
class Resp:
    status: int
    headers: dict
    body: bytes

    def json(self):
        return json.loads(self.body)

    @property
    def text(self):
        return self.body.decode()


async def call(app, method, path, body=None, headers=None, raw=None):
    payload = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")
    hdrs = [(b"host", b"test")]
    if payload:
        hdrs.append((b"content-type", b"application/json"))
    hdrs += [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
        "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "", "headers": hdrs,
        "client": ("1.2.3.4", 5000), "server": ("test", 80),
    }
    state = {"sent": False}
    out = {"status": None, "headers": {}, "body": b""}

    async def receive():
        if not state["sent"]:
            state["sent"] = True
            return {"type": "http.request", "body": payload, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(msg):
        if msg["type"] == "http.response.start":
            out["status"] = msg["status"]
            out["headers"] = {k.decode().lower(): v.decode() for k, v in msg["headers"]}
        elif msg["type"] == "http.response.body":
            out["body"] += msg.get("body", b"")

    await app(scope, receive, send)
    return Resp(out["status"], out["headers"], out["body"])


def make_route(name="m", local=2, cloud=1, clock=None, **kw):
    groups = [Group("local", [MockReplica(f"local-{i}") for i in range(local)], Picker())]
    if cloud:
        groups.append(Group("cloud", [MockReplica(f"cloud-{i}") for i in range(cloud)], Picker(), rewrite_model="cloud/x"))
    return ModelRoute(name, groups, clock=clock or Clock(), sleep=nosleep, **kw)


def shape_matches(example, actual, path="$"):
    """Documented example must be a structural subset of the real response."""
    if isinstance(example, dict):
        assert isinstance(actual, dict), f"{path}: expected object"
        for k, v in example.items():
            assert k in actual, f"{path}.{k} documented but missing from the real response"
            shape_matches(v, actual[k], f"{path}.{k}")
    elif isinstance(example, list) and example:
        assert isinstance(actual, list) and actual, f"{path}: expected non-empty array"
        shape_matches(example[0], actual[0], f"{path}[0]")
    elif isinstance(example, (int, float)) and not isinstance(example, bool):
        assert isinstance(actual, (int, float)) and not isinstance(actual, bool), f"{path}: expected number"
    elif isinstance(example, str):
        assert isinstance(actual, str), f"{path}: expected string"
    elif isinstance(example, bool):
        assert isinstance(actual, bool), f"{path}: expected boolean"
