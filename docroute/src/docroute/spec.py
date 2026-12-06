"""The single source of truth for the public API.

The gateway builds its routes from ENDPOINTS, the OpenAPI document is derived
from ENDPOINTS, and the docs generator renders ENDPOINTS, ERRORS and the numbers
in defaults.py. Change the API here and everything else follows (or CI fails)."""

from __future__ import annotations

from dataclasses import dataclass

from . import __version__
from .defaults import BASE_URL


@dataclass(frozen=True)
class Param:
    name: str
    where: str  # body | query | header
    type: str
    required: bool
    description: str
    obtain: str  # how the reader gets a valid value


@dataclass(frozen=True)
class Resp:
    status: int
    description: str
    example: object = None
    error_code: str | None = None


@dataclass(frozen=True)
class Endpoint:
    id: str
    method: str
    path: str
    summary: str
    description: str
    tag: str
    auth: bool = True
    rate_limit_per_min: int | None = None
    params: tuple = ()
    request_example: object = None
    responses: tuple = ()
    content_type: str = "application/json"  # of the success response
    limitations: tuple = ()


@dataclass(frozen=True)
class ErrorSpec:
    code: str
    status: int
    cause: str
    fix: str


def err_body(code: str, message: str) -> dict:
    return {"error": {"code": code, "type": "docroute_error", "message": message}}


ERRORS: tuple[ErrorSpec, ...] = (
    ErrorSpec(
        "invalid_request", 400,
        "The body is not valid JSON, `model` or `messages` is missing, a message role is not "
        "`system`, `user` or `assistant`, `messages` is empty, or `stream` is `true`.",
        "Fix the request body. Streaming is not supported yet: omit `stream` or set it to `false`.",
    ),
    ErrorSpec(
        "unauthorized", 401,
        "The `Authorization` header is missing, is not a `Bearer` token, or the key is unknown.",
        "Send `Authorization: Bearer <key>` with a key your operator listed in `DOCROUTE_API_KEYS`.",
    ),
    ErrorSpec(
        "model_not_found", 404,
        "`model` does not match any configured model. Names are case-sensitive.",
        "Call `GET /v1/models` and copy an `id` exactly.",
    ),
    ErrorSpec(
        "docs_unavailable", 404,
        "The gateway has no built documentation site to serve or ground answers on.",
        "Run `python -m docroute docs build` and restart, or point `docs_dir` at a built site.",
    ),
    ErrorSpec(
        "rate_limited", 429,
        "You exceeded the per-minute limit for this endpoint.",
        "Wait for the number of seconds in the `Retry-After` header, then retry.",
    ),
    ErrorSpec(
        "upstream_error", 502,
        "A backend rejected the request with a non-retryable status (for example HTTP 401 because "
        "the cloud API key environment variable is not set, or HTTP 400 because the prompt exceeds "
        "that backend's context window). Retryable failures are handled by fallback instead.",
        "Check the message for the backend's status, then fix the operator-side key or the prompt size.",
    ),
    ErrorSpec(
        "no_capacity", 503,
        "Every backend group for this model is evicted or has no ready replicas.",
        "Retry after the number of seconds in `Retry-After`. Operators: check replica readiness.",
    ),
)

_E = {e.code: e for e in ERRORS}


def _r(code: str, desc: str | None = None, message: str | None = None) -> Resp:
    e = _E[code]
    return Resp(e.status, desc or e.cause.split(".")[0] + ".", err_body(code, message or e.fix), code)


_MSGS = [
    {"role": "system", "content": "You are a concise assistant."},
    {"role": "user", "content": "Say hello in five words."},
]
_USAGE = {"prompt_tokens": 24, "completion_tokens": 9, "total_tokens": 33, "cached_tokens": 16}
_MESSAGES_PARAM = Param(
    "messages", "body", "array of {role, content}", True,
    "The conversation. Put stable content (system prompt, shared documents) FIRST and the changing "
    "part last: the router matches prompt prefixes to reuse a replica's KV cache.",
    "Build it in your application. Resend the full history each turn so later turns share a prefix.",
)
_MODEL_PARAM = Param(
    "model", "body", "string", True, "The model to run. The body field, not the URL, selects the backend pool.",
    "Call `GET /v1/models` and use an `id` from the response.",
)

ENDPOINTS: tuple[Endpoint, ...] = (
    Endpoint(
        id="chat_completions", method="POST", path="/v1/chat/completions", tag="Inference",
        summary="Create a chat completion",
        description=(
            "OpenAI-compatible chat completion. The router reads `model` from the body, picks the "
            "backend group by priority, then picks a replica inside the group by queue depth, KV-cache "
            "utilisation and prompt-prefix match. The response headers say where the request went."
        ),
        rate_limit_per_min=60,
        params=(
            _MODEL_PARAM, _MESSAGES_PARAM,
            Param("max_tokens", "body", "integer", False, "Maximum tokens to generate. Defaults to 256.", "Choose any positive integer."),
            Param("temperature", "body", "number", False, "Sampling temperature, passed through to the backend.", "Choose a number from 0 to 2."),
            Param("stream", "body", "boolean", False, "Must be `false` or omitted. Streaming is not supported yet.", "Omit it."),
        ),
        request_example={"model": "qwen4-35b-a3b", "messages": _MSGS, "max_tokens": 64},
        responses=(
            Resp(200, "The completion. Headers: `x-docroute-group`, `x-docroute-pod`, `x-docroute-prefix-match` (matched/total chunks), `x-docroute-attempts`.", {
                "id": "chatcmpl-0123456789ab", "object": "chat.completion", "model": "qwen4-35b-a3b",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "Hello there, friend, welcome!"}, "finish_reason": "stop"}],
                "usage": _USAGE,
            }),
            _r("invalid_request"), _r("unauthorized"), _r("model_not_found"), _r("rate_limited"),
            _r("upstream_error"), _r("no_capacity"),
        ),
        limitations=(
            "Non-streaming only.",
            "If a retryable failure forces fallback to a lower-priority group, the answer may come from a "
            "different model with a different context window and no warm cache. Check `x-docroute-group`.",
        ),
    ),
    Endpoint(
        id="list_models", method="GET", path="/v1/models", tag="Inference",
        summary="List models",
        description="Lists every model name you can pass as `model`, with the backend groups behind each, in priority order.",
        responses=(
            Resp(200, "The model list.", {"object": "list", "data": [{"id": "qwen4-35b-a3b", "object": "model", "groups": ["local", "cloud"]}]}),
            _r("unauthorized"),
        ),
        limitations=("The list is not paginated; see Pagination.",),
    ),
    Endpoint(
        id="docs_ask", method="POST", path="/v1/docs/ask", tag="Docs",
        summary="Ask the documentation",
        description=(
            "Answers a question grounded in these docs. The full documentation is sent as a stable prefix "
            "of every prompt, so repeated questions reuse a warm KV cache on the replica that holds it."
        ),
        rate_limit_per_min=20,
        params=(
            Param("question", "body", "string", True, "Your question about DocRoute.", "Type it."),
            Param("model", "body", "string", False, "Model to answer with. Defaults to the operator's `docs_model`.", "Call `GET /v1/models`."),
        ),
        request_example={"question": "What does warm_docs do?"},
        responses=(
            Resp(200, "The answer and where it was served.", {
                "answer": "It sends one tiny request to every ready replica at startup so the docs prefix is already cached.",
                "routing": {"group": "local", "pod": "local-0", "prefix_match": "30/32", "attempts": 1},
                "usage": _USAGE,
            }),
            _r("invalid_request"), _r("unauthorized"), _r("docs_unavailable"), _r("rate_limited"), _r("no_capacity"),
        ),
        limitations=("Answers are only as good as the model behind `docs_model`. Verify anything critical against the reference pages.",),
    ),
    Endpoint(
        id="explain_routing", method="POST", path="/v1/routing/explain", tag="Operations",
        summary="Explain a routing decision",
        description=(
            "Scores every replica for a request exactly as `POST /v1/chat/completions` would, but sends nothing "
            "to any backend and records nothing in the prefix index."
        ),
        rate_limit_per_min=30,
        params=(_MODEL_PARAM, _MESSAGES_PARAM),
        request_example={"model": "qwen4-35b-a3b", "messages": _MSGS},
        responses=(
            Resp(200, "Per-group, per-replica scores.", {
                "model": "qwen4-35b-a3b", "prompt_chunks": 2,
                "groups": [{"name": "local", "evicted": False, "chosen": "local-0", "pods": [
                    {"id": "local-0", "queue_depth": 0, "kv_util": 0.0, "prefix_match_chunks": 0, "score": 4.0}]}],
            }),
            _r("invalid_request"), _r("unauthorized"), _r("model_not_found"), _r("rate_limited"),
        ),
    ),
    Endpoint(
        id="docs_llms", method="GET", path="/llms.txt", tag="Docs", auth=False, content_type="text/plain",
        summary="Documentation index for AI agents",
        description="A short markdown index of every documentation page, following the llms.txt convention.",
        responses=(Resp(200, "Markdown index.", "# DocRoute\n> ..."), _r("docs_unavailable")),
    ),
    Endpoint(
        id="docs_llms_full", method="GET", path="/llms-full.txt", tag="Docs", auth=False, content_type="text/plain",
        summary="Full documentation as one file",
        description="Every documentation page concatenated in a stable order. This exact text is the shared prefix used by `POST /v1/docs/ask`.",
        responses=(Resp(200, "Markdown text.", "# DocRoute documentation (full text)\n> ..."), _r("docs_unavailable")),
    ),
    Endpoint(
        id="openapi", method="GET", path="/openapi.json", tag="Docs", auth=False,
        summary="OpenAPI document",
        description="The machine-readable API description. It is generated from the same registry the gateway routes from.",
        responses=(Resp(200, "OpenAPI 3.1 JSON.", {"openapi": "3.1.0", "info": {"title": "DocRoute", "version": __version__}, "paths": {}}),),
    ),
    Endpoint(
        id="health", method="GET", path="/healthz", tag="Operations", auth=False,
        summary="Health and replica readiness",
        description="Reports, per model and group, how many replicas are ready and whether the group is currently evicted.",
        responses=(Resp(200, "Readiness per model and group.", {
            "status": "ok", "models": {"qwen4-35b-a3b": {"groups": [{"name": "local", "ready_pods": 2, "total_pods": 2, "evicted": False}]}}}),),
    ),
    Endpoint(
        id="metrics", method="GET", path="/metrics", tag="Operations", auth=False, content_type="text/plain",
        summary="Prometheus metrics",
        description="Request, fallback, error and prefix-match counters plus per-replica queue depth, in Prometheus text format.",
        responses=(Resp(200, "Prometheus exposition text.", "# TYPE docroute_requests_total counter\n"),),
    ),
)

ENDPOINTS_BY_ID = {e.id: e for e in ENDPOINTS}


def openapi() -> dict:
    paths: dict = {}
    for e in ENDPOINTS:
        op: dict = {"operationId": e.id, "summary": e.summary, "description": e.description, "tags": [e.tag], "responses": {}}
        if e.auth:
            op["security"] = [{"bearerAuth": []}]
        body_params = [p for p in e.params if p.where == "body"]
        if body_params:
            op["requestBody"] = {
                "required": True,
                "content": {"application/json": {
                    "schema": {
                        "type": "object",
                        "required": [p.name for p in body_params if p.required],
                        "properties": {p.name: {"type": p.type.split(" ")[0], "description": p.description} for p in body_params},
                    },
                    **({"example": e.request_example} if e.request_example else {}),
                }},
            }
        for r in e.responses:
            ctype = e.content_type if r.status == 200 else "application/json"
            op["responses"][str(r.status)] = {"description": r.description, "content": {ctype: {"example": r.example}}}
        if e.rate_limit_per_min:
            op["x-rate-limit-per-minute"] = e.rate_limit_per_min
        paths.setdefault(e.path, {})[e.method.lower()] = op
    return {
        "openapi": "3.1.0",
        "info": {"title": "DocRoute", "version": __version__, "description": "Prefix-cache-aware LLM gateway with self-generated docs."},
        "servers": [{"url": BASE_URL}],
        "paths": paths,
        "components": {"securitySchemes": {"bearerAuth": {"type": "http", "scheme": "bearer"}}},
    }
