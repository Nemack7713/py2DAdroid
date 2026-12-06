from __future__ import annotations

import asyncio
import contextlib
import time
import uuid

from starlette.applications import Starlette
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

from . import spec
from .ask import DocsContext
from .config import Config, build_routes, load_config
from .defaults import DEFAULT_MAX_TOKENS
from .fallback import Dispatched, ModelRoute, NoCapacity
from .metrics import Metrics
from .ratelimit import RateLimiter
from .types import ChatRequest, UpstreamError

ROLES = {"system", "user", "assistant"}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.headers = status, code, message, headers or {}


def parse_chat(body) -> ChatRequest:
    bad = lambda m: ApiError(400, "invalid_request", m)
    if not isinstance(body, dict):
        raise bad("body must be a JSON object")
    model = body.get("model")
    if not isinstance(model, str) or not model:
        raise bad("`model` is required and must be a string")
    msgs = body.get("messages")
    if not isinstance(msgs, list) or not msgs:
        raise bad("`messages` is required and must be a non-empty array")
    for m in msgs:
        if not (isinstance(m, dict) and m.get("role") in ROLES and isinstance(m.get("content"), str)):
            raise bad("each message needs a `role` of system, user or assistant and a string `content`")
    if body.get("stream"):
        raise bad("streaming is not supported yet; omit `stream` or set it to false")
    mt = body.get("max_tokens", DEFAULT_MAX_TOKENS)
    if isinstance(mt, bool) or not isinstance(mt, int) or mt < 1:
        raise bad("`max_tokens` must be a positive integer")
    temp = body.get("temperature")
    if temp is not None and (isinstance(temp, bool) or not isinstance(temp, (int, float))):
        raise bad("`temperature` must be a number")
    return ChatRequest(model, msgs, mt, temp)


class GatewayState:
    def __init__(
        self,
        cfg: Config,
        *,
        routes: dict[str, ModelRoute] | None = None,
        clock=time.monotonic,
        rate_limits: dict[str, int] | None = None,
    ):
        self.cfg = cfg
        self.clock = clock
        self.routes = routes if routes is not None else build_routes(cfg, clock=clock)
        self.metrics = Metrics()
        self.limiter = RateLimiter(clock)
        self.api_keys = set(cfg.api_keys)
        self.docs = DocsContext(cfg.docs_dir)
        self.rate_limits = {e.id: e.rate_limit_per_min for e in spec.ENDPOINTS if e.rate_limit_per_min}
        self.rate_limits.update(rate_limits or {})

    # ---------- shared plumbing ----------
    def route(self, model: str) -> ModelRoute:
        r = self.routes.get(model)
        if r is None:
            raise ApiError(404, "model_not_found", f"unknown model {model!r}; call GET /v1/models")
        return r

    async def dispatch(self, creq: ChatRequest) -> Dispatched:
        route = self.route(creq.model)
        try:
            d = await route.dispatch(creq)
        except NoCapacity as e:
            raise ApiError(503, "no_capacity", str(e), {"Retry-After": str(e.retry_after_s)}) from e
        except UpstreamError as e:
            raise ApiError(502, "upstream_error", f"{e.message} (upstream status {e.status})") from e
        self.metrics.inc("requests_total", model=creq.model, group=d.group, status=200)
        self.metrics.observe_match(d.decision.matched_chunks, d.decision.total_chunks)
        if d.group != route.groups[0].name:
            self.metrics.inc("fallbacks_total", model=creq.model)
        return d

    @staticmethod
    def headers(d: Dispatched) -> dict:
        return {
            "x-docroute-group": d.group,
            "x-docroute-pod": d.pod,
            "x-docroute-prefix-match": f"{d.decision.matched_chunks}/{d.decision.total_chunks}",
            "x-docroute-attempts": str(d.attempts),
        }

    @staticmethod
    def usage(d: Dispatched) -> dict:
        c = d.completion
        return {
            "prompt_tokens": c.prompt_tokens,
            "completion_tokens": c.completion_tokens,
            "total_tokens": c.prompt_tokens + c.completion_tokens,
            "cached_tokens": c.cached_tokens,
        }

    async def _json(self, request):
        try:
            return await request.json()
        except Exception:
            raise ApiError(400, "invalid_request", "body is not valid JSON")

    # ---------- handlers (one per spec.Endpoint id) ----------
    async def h_chat_completions(self, request):
        creq = parse_chat(await self._json(request))
        d = await self.dispatch(creq)
        body = {
            "id": f"chatcmpl-{uuid.uuid4().hex[:12]}",
            "object": "chat.completion",
            "model": creq.model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": d.completion.content}, "finish_reason": "stop"}],
            "usage": self.usage(d),
        }
        return JSONResponse(body, headers=self.headers(d))

    async def h_list_models(self, request):
        data = [{"id": n, "object": "model", "groups": [g.name for g in r.groups]} for n, r in self.routes.items()]
        return JSONResponse({"object": "list", "data": data})

    async def h_docs_ask(self, request):
        body = await self._json(request)
        q = body.get("question") if isinstance(body, dict) else None
        if not isinstance(q, str) or not q.strip():
            raise ApiError(400, "invalid_request", "`question` is required and must be a non-empty string")
        model = body.get("model") or self.cfg.docs_model or next(iter(self.routes), None)
        if not isinstance(model, str):
            raise ApiError(400, "invalid_request", "`model` must be a string")
        msgs = self.docs.messages(q)
        if msgs is None:
            raise ApiError(404, "docs_unavailable", "no built documentation site found; run `python -m docroute docs build`")
        d = await self.dispatch(ChatRequest(model, msgs, self.cfg.docs_max_tokens))
        routing = {"group": d.group, "pod": d.pod, "prefix_match": f"{d.decision.matched_chunks}/{d.decision.total_chunks}", "attempts": d.attempts}
        return JSONResponse({"answer": d.completion.content, "routing": routing, "usage": self.usage(d)}, headers=self.headers(d))

    async def h_explain_routing(self, request):
        creq = parse_chat(await self._json(request))
        return JSONResponse(self.route(creq.model).explain(creq))

    def _doc(self, text: str | None) -> Response:
        if text is None:
            raise ApiError(404, "docs_unavailable", "no built documentation site found")
        return PlainTextResponse(text)

    async def h_docs_llms(self, request):
        return self._doc(self.docs.llms())

    async def h_docs_llms_full(self, request):
        return self._doc(self.docs.full())

    async def h_openapi(self, request):
        return JSONResponse(spec.openapi())

    async def h_health(self, request):
        now = self.clock()
        models = {
            n: {"groups": [{"name": g.name, "ready_pods": len(g.ready_states()), "total_pods": len(g.pods), "evicted": g.is_evicted(now)} for g in r.groups]}
            for n, r in self.routes.items()
        }
        return JSONResponse({"status": "ok", "models": models})

    async def h_metrics(self, request):
        gauges = [(p.id, p.state().queue_depth) for r in self.routes.values() for g in r.groups for p in g.pods]
        return PlainTextResponse(self.metrics.render(gauges))

    # ---------- guard: auth -> rate limit -> handler -> error mapping ----------
    def guard(self, ep: spec.Endpoint, handler):
        async def run(request):
            try:
                client = request.client.host if request.client else "anon"
                if ep.auth and self.api_keys:
                    auth = request.headers.get("authorization", "")
                    key = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
                    if key not in self.api_keys:
                        raise ApiError(401, "unauthorized", "missing or unknown API key")
                    client = key
                limit = self.rate_limits.get(ep.id)
                if limit:
                    ok, _, retry = self.limiter.check(client, ep.id, limit)
                    if not ok:
                        raise ApiError(429, "rate_limited", f"limit of {limit} requests per minute exceeded", {"Retry-After": str(retry)})
                return await handler(request)
            except ApiError as e:
                self.metrics.inc("errors_total", code=e.code)
                return JSONResponse(spec.err_body(e.code, e.message), status_code=e.status, headers=e.headers)

        return run

    @contextlib.asynccontextmanager
    async def lifespan(self, app):
        await self.warm()
        yield

    async def warm(self) -> int:
        """Pre-load the docs prefix on every replica of the docs model."""
        if not self.cfg.warm_docs:
            return 0
        model = self.cfg.docs_model
        msgs = self.docs.messages("warmup")
        if not model or model not in self.routes or msgs is None:
            return 0
        return await self.routes[model].warm(msgs)


def build_app(state: GatewayState) -> Starlette:
    handlers = {e.id: getattr(state, f"h_{e.id}") for e in spec.ENDPOINTS}  # AttributeError = spec/handler drift
    return Starlette(
        routes=[Route(e.path, state.guard(e, handlers[e.id]), methods=[e.method]) for e in spec.ENDPOINTS],
        lifespan=state.lifespan,
    )


def create_app() -> Starlette:
    return build_app(GatewayState(load_config()))
