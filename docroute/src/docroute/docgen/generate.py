"""Docs-as-code: render the documentation site from the registry and constants.

Shape follows the roadmap in the API-docs article: Documentation tab (intro,
quickstart, task guides) + API reference tab (introduction, authentication,
errors, rate limits, pagination, endpoints with six sections each), plus
llms.txt / llms-full.txt for AI agents. Pages are self-contained and lead with
the answer."""

from __future__ import annotations

import json
import pprint
from pathlib import Path

from .. import defaults as D
from .. import spec

SUMMARY = "Prefix-cache-aware LLM gateway whose documentation is generated from the same registry that defines its API."
W = D.SCORER_WEIGHTS


def _j(o) -> str:
    return json.dumps(o, indent=2)


def _table(head: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(str(c).replace("\n", " ") for c in r) + " |" for r in rows]
    return "\n".join(out)


# ------------------------------------------------------------------ guides
def page_index() -> str:
    return f"""# DocRoute

DocRoute is an OpenAI-compatible LLM gateway that sends each request to the replica most likely to already hold its prompt prefix in KV cache, falls back to a cloud API when local capacity is gone, and generates this documentation from the code that defines its API.

## The problem it solves

- A round-robin load balancer ignores which replica already processed a conversation, so every turn recomputes the prompt prefill and time to first token suffers.
- Hand-written API docs drift from the API they describe.

## How it works

1. You call one endpoint, `POST /v1/chat/completions`, and choose the backend with the `model` field in the body.
2. Inside a backend group the router scores each replica from 0 to 1 on three scorers and adds the weighted scores: queue depth (weight {W['queue']:g}), free KV cache (weight {W['kv']:g}), prompt-prefix match (weight {W['prefix']:g}). The highest total wins.
3. If a group fails with a retryable error, it is skipped for {D.EVICT_BASE_S:g} seconds and the request is replayed on the next group.
4. The documentation you are reading is built from the endpoint registry, and its full text is the shared prefix of every `POST /v1/docs/ask` request, so asking the docs is itself a prefix-cache workload.

## Who this is for

- **Application developers** calling an OpenAI-style API: start with the [Quickstart](quickstart.md).
- **Platform operators** running replicas: read [Prefix-cache routing](guides/prefix-cache-routing.md) and [Fallback](guides/fallback.md).
- **Documentation maintainers**: read [Keeping docs accurate](guides/keeping-docs-accurate.md).

## Next steps

Run the [Quickstart](quickstart.md), then browse the API reference starting at [Introduction](reference/introduction.md).
"""


def page_quickstart() -> str:
    msgs = spec.ENDPOINTS_BY_ID["chat_completions"].request_example
    return f"""# Quickstart

Send your first request and see which replica served it, in about two minutes.

## Prerequisites

- Python 3.11 or newer with `starlette`, `uvicorn` and `pyyaml` installed.
- A checkout of the project. The default config simulates every backend, so no GPU is needed.

## Steps

1. Build the docs site (needed for the docs endpoints): `python -m docroute docs build`
2. Start the gateway: `python -m docroute serve`. It listens on {D.BASE_URL}.
3. List models: `curl -s {D.BASE_URL}/v1/models`. Copy an `id`.
4. Send a request. Add `-i` to see the routing headers.

```bash
curl -si {D.BASE_URL}/v1/chat/completions \\
  -H "Content-Type: application/json" \\
  -d '{json.dumps(msgs)}'
```

5. Send the same request again. `x-docroute-prefix-match` now shows a non-zero `matched/total`, because the router remembers which replica already saw that prefix.
6. Ask the docs: `curl -s {D.BASE_URL}/v1/docs/ask -H "Content-Type: application/json" -d '{{"question": "What does warm_docs do?"}}'`

## Limitations

- Authentication is off unless the operator sets `DOCROUTE_API_KEYS`. See [Authentication](reference/authentication.md).
- Streaming is not supported. Set `stream` to `false` or omit it.
- With the default simulated backends, answers are canned. Point `DOCROUTE_CONFIG` at real endpoints for real output.

## Next steps

Learn why the second request matched: [Prefix-cache routing](guides/prefix-cache-routing.md).
"""


def page_prefix() -> str:
    return f"""# Prefix-cache routing

Requests that share a prompt prefix are sent to the replica that already holds that prefix in KV cache, unless that replica is too busy.

## Prerequisites

- A model group with two or more replicas. With one replica there is nothing to choose between.
- Backends that reuse cached prompt prefixes: vLLM with `--enable-prefix-caching`, or llama.cpp `llama-server` (it keeps a prompt cache per slot; confirm for your build). Check `usage.cached_tokens` in responses to see whether your backend really reuses the prefix.

## How a replica is chosen

1. The prompt is rendered and split into chunks of {D.CHUNK_TOKENS} tokens. Each chunk hash includes the previous one, so a hash match implies the whole leading prefix matched.
2. The router keeps, per replica, the set of chunk hashes it has sent there.
3. Each scorer grades every ready replica from 0 to 1:
   - `queue`: fewer queued requests scores higher, normalised across the group.
   - `kv`: `1 - KV cache utilisation`.
   - `prefix`: fraction of the prompt's chunks already on that replica.
4. Grades are multiplied by weights (queue {W['queue']:g}, kv {W['kv']:g}, prefix {W['prefix']:g}) and summed. The highest total wins; ties go to the lower queue, then the first replica.

## Write prompts that cache well

- Put stable content first: system prompt, tool definitions, shared documents. Put the changing question last.
- Resend the whole conversation each turn so each turn extends the previous prompt.
- Never put timestamps or request ids at the start of a prompt.

## See a decision

`POST /v1/routing/explain` returns every replica's scores without sending anything or recording anything. The `x-docroute-prefix-match` header on a completion shows what the chosen replica had.

## Limitations

- Affinity is best effort. A busy, nearly full warm replica loses to an idle cold one, by design.
- The prefix index lives in gateway memory and is empty after a restart. Run one gateway instance per model pool, or accept that each instance builds its own index.
- Traffic that reaches a backend without passing through the gateway makes the index stale.
- Token counts here are an approximation (words and punctuation), used only for chunking, never for billing.

## Next steps

[Fallback](fallback.md) explains what happens when a group stops answering.
"""


def page_fallback() -> str:
    return f"""# Fallback

When your local replicas cannot serve a request, DocRoute replays it on the next backend group instead of returning an error.

## Prerequisites

- A model with at least two groups in the config, for example `local` then `cloud`.
- For a cloud group: an API key in the environment variable named by `api_key_env`. Keys are never read from the config file.

## Steps (what happens to one request)

1. The router tries the first group that is not evicted.
2. If the group has no ready replicas, or a replica answers HTTP 429, 502, 503 or 504, or is unreachable, the group is evicted.
3. After {D.RETRY_DELAY_S * 1000:g} ms the same request is replayed on the next group, with `model` rewritten to that group's `rewrite_model` if one is set.
4. The response header `x-docroute-group` names the group that answered and `x-docroute-attempts` how many were tried.

The request that discovers an outage is retried automatically, so the client sees a normal response, not a 503.

## Eviction window

A failing group is skipped for {D.EVICT_BASE_S:g} seconds. Each consecutive failure doubles the window, up to {D.EVICT_MAX_S:g} seconds. One success resets it. When the window ends the group is tried first again, so local capacity regains priority as soon as replicas are ready.

If every group is evicted, the response is `503 no_capacity` with a `Retry-After` header.

## Limitations

- Fallback can change the model, its context window and its latency, and the cloud group has no warm cache for your prefix. Check `x-docroute-group` if that matters.
- Non-retryable backend errors (for example HTTP 400 or 401) are not retried: they become `502 upstream_error`.
- Fallback applies to non-streaming requests only, because streaming is not supported.

## Next steps

See every error in [Errors](../reference/errors.md).
"""


def page_ask() -> str:
    return f"""# Ask the docs

`POST /v1/docs/ask` answers questions about DocRoute using this documentation as context.

## Prerequisites

- A built docs site (`python -m docroute docs build`) available to the gateway through `docs_dir`.
- A model configured as `docs_model`.

## Steps

1. Send `{{"question": "..."}}` to `POST /v1/docs/ask`.
2. Read `answer`, and `routing.prefix_match` to see how much of the prompt was already cached.

## Why this is fast

Every request begins with the same system message: fixed instructions followed by the complete contents of `llms-full.txt`. Only the question differs, so after the first request a replica holds almost the whole prompt in cache. At startup the gateway sends one tiny request to every ready replica of the docs model so the prefix is resident before the first real question (`warm_docs: true`).

## Give the docs their own pool

The docs prefix is large (about 10,000 tokens). On a replica whose cache is barely bigger than that, it pushes chat conversations out of cache. Configure `docs_model` as a separate model name backed by its own replicas, as in the default config, so docs and chat never share a KV cache.

## Test the docs with realistic questions

`python -m docroute eval` asks a list of real user questions through the gateway and checks each answer for the expected fact. A failing question means the docs do not state that fact clearly enough.

## Reasoning models

Some models think before they answer (Qwen4-35B-A3B has thinking on by default). Thinking tokens count against `max_tokens`, so a small budget can end before any answer appears. Ask requests use `docs_max_tokens` (default 1024). To control a backend's reasoning effort, add its field under that group's `extra_body` in the config; field names differ between backends, so check your backend's documentation.

## Limitations

- Answer quality depends on the model behind `docs_model`. With the simulated backend the answer is the best-matching documentation section, not generated text.
- Rate limit: {spec.ENDPOINTS_BY_ID['docs_ask'].rate_limit_per_min} requests per minute.

## Next steps

[Keeping docs accurate](keeping-docs-accurate.md).
"""


def page_accuracy() -> str:
    return f"""# Keeping docs accurate

The documentation is generated, so it changes when the code changes, and CI fails if the two disagree.

## Prerequisites

- The repository checked out with Python 3.11 or newer.

## Steps

1. Change the API in `src/docroute/spec.py` (endpoints, parameters, errors, rate limits) or a value in `src/docroute/defaults.py`.
2. Run `python -m docroute docs build`. It rewrites `docs-site/`, including `openapi.json`, `llms.txt` and `llms-full.txt`.
3. Run `python -m docroute docs check`. It fails if the committed site differs from a fresh build, if any endpoint page lacks one of the six sections, if an error code is undocumented, or if an `llms.txt` link is dead.
4. Run the tests. Contract tests execute every documented request example against the real gateway and compare the response shape to the documented example.
5. Open a pull request. A person reviews the generated diff before merge.

## What stays hand-written

The guides in this section are written by people in `docgen/generate.py`. Numbers inside them (weights, eviction window, rate limits) come from `defaults.py` and `spec.py`, so they cannot go stale.

## Feed production back into the docs

`python -m docroute docs build --observed-metrics http://localhost:8080/metrics` adds an "Observed in your deployment" table to [Errors](../reference/errors.md), counting which errors your gateway really returned. Use it to find the edge cases worth documenting better.

## Limitations

- Drift checking proves docs match the registry and the registry matches the gateway's behaviour for the documented examples. It cannot tell you the prose is clear; that still takes a reader.

## Next steps

Start from the [Introduction](../index.md) or the [API reference](../reference/introduction.md).
"""


# --------------------------------------------------------------- reference
def page_ref_intro() -> str:
    codes = sorted({r.status for e in spec.ENDPOINTS for r in e.responses})
    names = {200: "Success", 400: "Invalid request", 401: "Unauthorized", 404: "Not found", 429: "Rate limited", 502: "Upstream error", 503: "No capacity"}
    rows = [[str(c), names.get(c, "")] for c in codes]
    return f"""# API reference introduction

## Base URL and environments

`{D.BASE_URL}` when run locally. There is no hosted environment: you run the gateway, so test and live differ only by the backends in your config (simulated `mock` backends for test, real endpoints for live).

## Content type

Requests with a body use `Content-Type: application/json`. Responses are JSON except `/llms.txt`, `/llms-full.txt` and `/metrics`, which are `text/plain`.

## Streaming

Streaming responses are not supported yet. Omit `stream` or set it to `false`; `stream: true` is rejected with `400 invalid_request`.

## Response codes

{_table(["Code", "Meaning"], rows)}

Every error body has the same shape: `{{"error": {{"code": "...", "type": "docroute_error", "message": "..."}}}}`. See [Errors](errors.md).

## Endpoints

{_table(["Method", "Path", "Summary"], [[e.method, f"[{e.path}](endpoints/{e.id}.md)", e.summary] for e in spec.ENDPOINTS])}

## Next steps

[Authentication](authentication.md).
"""


def page_auth() -> str:
    return """# Authentication

Send an API key as a bearer token: `Authorization: Bearer <key>`.

## Get a key

Keys are not issued by an endpoint. The operator lists them, comma-separated, in the `DOCROUTE_API_KEYS` environment variable (or `api_keys` in the config) before starting the gateway. Ask your operator.

## Steps

1. Export the key: `export DOCROUTE_API_KEY=<key>`
2. Send it on every request that needs authentication: `curl -H "Authorization: Bearer $DOCROUTE_API_KEY" ...`

## Which endpoints need a key

""" + _table(["Endpoint", "Key required"], [[f"`{e.method} {e.path}`", "yes" if e.auth else "no"] for e in spec.ENDPOINTS]) + """

## Edge cases

- If the operator sets no keys, authentication is disabled for every endpoint. Use this for local development only.
- A missing, malformed or unknown key returns `401 unauthorized`. Authentication is checked before rate limits and before the body is read.
- Rate limits are counted per key. With authentication disabled they are counted per client address.
"""


def page_errors(observed: dict[str, int] | None) -> str:
    rows = [[f"`{e.code}`", str(e.status), e.cause, e.fix] for e in spec.ERRORS]
    extra = ""
    if observed:
        known = {e.code for e in spec.ERRORS}
        obs = [[f"`{c}`", str(n), "" if c in known else "undocumented!"] for c, n in sorted(observed.items())]
        extra = "\n## Observed in your deployment\n\nCounts from your gateway's `/metrics`.\n\n" + _table(["Code", "Count", "Note"], obs) + "\n"
    return f"""# Errors

Every error returns `{{"error": {{"code": "<code>", "type": "docroute_error", "message": "<detail>"}}}}`. Switch on `code`, not on `message`.

{_table(["Code", "HTTP status", "Cause", "Fix"], rows)}

## Edge cases that are not errors

- **Silent fallback.** If your local group fails, the request that finds out is retried on the next group and you receive `200`. Look at the `x-docroute-group` response header. See [Fallback](../guides/fallback.md).
- **Cold start.** After a gateway restart the prefix index is empty, so `x-docroute-prefix-match` is `0/n` until traffic repeats.
- **Retry-After.** `429 rate_limited` and `503 no_capacity` include a `Retry-After` header in whole seconds.
{extra}"""


def page_rate() -> str:
    rows = [[f"`{e.method} {e.path}`", str(e.rate_limit_per_min) if e.rate_limit_per_min else "none"] for e in spec.ENDPOINTS]
    return f"""# Rate limits

Limits are per endpoint and per client (API key, or client address when authentication is disabled), in requests per minute.

{_table(["Endpoint", "Limit per minute"], rows)}

## How the limit works

Each client has a token bucket per endpoint. The bucket holds as many tokens as the limit and refills continuously, so a burst up to the limit is allowed and capacity returns smoothly rather than all at once on the minute.

## When you hit it

The response is `429` with error code `rate_limited` and a `Retry-After` header holding the number of seconds until one request is allowed again. Wait that long, then retry. Do not retry immediately in a loop.

## Limitations

Operators cannot change these numbers in the config; they are defined with the API. Counters live in gateway memory and reset on restart.
"""


def page_pagination() -> str:
    return """# Pagination

No DocRoute endpoint is paginated. `GET /v1/models` returns every configured model in one response, and no endpoint accepts `limit`, `cursor` or `page` parameters.
"""


def _example_code(e: spec.Endpoint) -> str:
    url = D.BASE_URL + e.path
    hdr_c = []
    if e.auth:
        hdr_c.append('-H "Authorization: Bearer $DOCROUTE_API_KEY"')
    if e.request_example is not None:
        hdr_c.append('-H "Content-Type: application/json"')
    curl = f"curl -s {'-X POST ' if e.method == 'POST' else ''}{url}" + "".join(f" \\\n  {h}" for h in hdr_c)
    if e.request_example is not None:
        curl += f" \\\n  -d '{json.dumps(e.request_example)}'"
    py_h = '{"Authorization": "Bearer " + os.environ["DOCROUTE_API_KEY"]}' if e.auth else None
    py = ["import os", "import requests", ""] if e.auth else ["import requests", ""]
    args = [f'"{url}"']
    if py_h:
        args.append(f"headers={py_h}")
    if e.request_example is not None:
        args.append("json=" + pprint.pformat(e.request_example, sort_dicts=False, width=70).replace("\n", "\n    "))
    py.append(f"resp = requests.{e.method.lower()}(" + ", ".join(args) + ", timeout=60)")
    py.append("print(resp.status_code, resp.text)")
    js_opts = [f'method: "{e.method}"']
    if e.auth:
        js_opts.append('headers: { Authorization: `Bearer ${process.env.DOCROUTE_API_KEY}`' + (', "Content-Type": "application/json"' if e.request_example is not None else "") + " }")
    elif e.request_example is not None:
        js_opts.append('headers: { "Content-Type": "application/json" }')
    if e.request_example is not None:
        js_opts.append(f"body: JSON.stringify({json.dumps(e.request_example)})")
    js = f'const resp = await fetch("{url}", {{ {", ".join(js_opts)} }});\nconsole.log(resp.status, await resp.text());'
    return f"**curl**\n\n```bash\n{curl}\n```\n\n**Python**\n\n```python\n" + "\n".join(py) + f"\n```\n\n**JavaScript**\n\n```javascript\n{js}\n```"


def page_endpoint(e: spec.Endpoint) -> str:
    hdr_rows = []
    if e.auth:
        hdr_rows.append(["`Authorization`", "yes (when the operator enabled keys)", "`Bearer <key>`. See [Authentication](../authentication.md)."])
    if e.request_example is not None:
        hdr_rows.append(["`Content-Type`", "yes", "`application/json`"])
    headers = _table(["Header", "Required", "Value"], hdr_rows) if hdr_rows else "No request headers are required."
    params = (
        _table(["Name", "In", "Type", "Required", "Description", "How to get a value"],
               [[f"`{p.name}`", p.where, p.type, "yes" if p.required else "no", p.description, p.obtain] for p in e.params])
        if e.params else "This endpoint takes no parameters."
    )
    ok = [r for r in e.responses if r.status == 200][0]
    ok_body = json.dumps(ok.example, indent=2) if e.content_type == "application/json" else str(ok.example)
    fmt = "json" if e.content_type == "application/json" else "text"
    fail = [r for r in e.responses if r.status != 200]
    fail_rows = [[str(r.status), f"`{r.error_code}`", r.description] for r in fail]
    fail_tbl = _table(["Status", "Error code", "When"], fail_rows) if fail else "None beyond the errors in [Errors](../errors.md)."
    fail_ex = ""
    if fail:
        r0 = fail[0]
        fail_ex = f"\nExample (`{r0.status}`):\n\n```json\n{json.dumps(r0.example, indent=2)}\n```\n"
    lim = ("\n## Limitations\n\n" + "\n".join(f"- {x}" for x in e.limitations) + "\n") if e.limitations else ""
    rl = f"\n\nRate limit: {e.rate_limit_per_min} requests per minute. See [Rate limits](../rate-limits.md)." if e.rate_limit_per_min else ""
    return f"""# {e.summary}

`{e.method} {e.path}`

## HTTP method

`{e.method}`

## Description

{e.description}{rl}

## Headers

{headers}

## Parameters

{params}

## Request examples

{_example_code(e)}

## Responses

### Success

`200`: {ok.description}

```{fmt}
{ok_body}
```

### Failure

{fail_tbl}
{fail_ex}{lim}"""


# ------------------------------------------------------------------- site
SECTIONS = [
    ("Guides", [
        ("index.md", "Introduction", "What DocRoute is, how routing and fallback work, who should read what.", page_index),
        ("quickstart.md", "Quickstart", "Run the gateway and send your first request.", page_quickstart),
        ("guides/prefix-cache-routing.md", "Prefix-cache routing", "How replicas are scored and how to write cache-friendly prompts.", page_prefix),
        ("guides/fallback.md", "Fallback", "Priority groups, eviction window and retry behaviour.", page_fallback),
        ("guides/ask-the-docs.md", "Ask the docs", "Docs-grounded Q&A that reuses a shared cached prefix.", page_ask),
        ("guides/keeping-docs-accurate.md", "Keeping docs accurate", "Generate, drift-check and review the docs.", page_accuracy),
    ]),
    ("API reference", [
        ("reference/introduction.md", "API reference introduction", "Base URL, content type, response codes.", page_ref_intro),
        ("reference/authentication.md", "Authentication", "Bearer keys and which endpoints need them.", page_auth),
        ("reference/errors.md", "Errors", "Every error code, its cause and fix.", None),  # needs `observed`
        ("reference/rate-limits.md", "Rate limits", "Per-endpoint limits and 429 handling.", page_rate),
        ("reference/pagination.md", "Pagination", "No endpoint is paginated.", page_pagination),
    ]),
]


def build_pages(observed: dict[str, int] | None = None) -> dict[str, str]:
    """Return {relative path: content} for the whole site. Deterministic."""
    pages: dict[str, str] = {}
    md_order: list[tuple[str, str, str, str]] = []  # (path, title, blurb, section)
    for section, items in SECTIONS:
        for path, title, blurb, fn in items:
            pages[path] = page_errors(observed) if path == "reference/errors.md" else fn()
            md_order.append((path, title, blurb, section))
    ep_items = []
    for e in spec.ENDPOINTS:
        p = f"reference/endpoints/{e.id}.md"
        pages[p] = page_endpoint(e)
        ep_items.append((p, f"{e.method} {e.path}", e.summary))
    pages["openapi.json"] = json.dumps(spec.openapi(), indent=2) + "\n"

    llms = [f"# DocRoute", "", f"> {SUMMARY}", ""]
    for section, items in SECTIONS:
        llms += [f"## {section}", ""] + [f"- [{t}]({p}): {b}" for p, t, b, s in md_order if s == section] + [""]
        if section == "API reference":
            llms += ["## Endpoints", ""] + [f"- [{t}]({p}): {b}" for p, t, b in ep_items] + [""]
    llms += ["## Machine-readable", "", "- [OpenAPI](openapi.json): OpenAPI 3.1 description generated from the endpoint registry.", ""]
    pages["llms.txt"] = "\n".join(llms)

    full = ["# DocRoute documentation (full text)", "", f"> {SUMMARY}", ""]
    ordered = [p for p, *_ in md_order] + [p for p, *_ in ep_items]
    for p in ordered:
        full += [f"<!-- page: {p} -->", pages[p].rstrip(), ""]
    pages["llms-full.txt"] = "\n".join(full)
    return pages


def write_site(out_dir: str | Path, observed: dict[str, int] | None = None) -> list[str]:
    out = Path(out_dir)
    pages = build_pages(observed)
    for rel, text in pages.items():
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return sorted(pages)
