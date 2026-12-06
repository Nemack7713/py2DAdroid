# API reference introduction

## Base URL and environments

`http://localhost:8080` when run locally. There is no hosted environment: you run the gateway, so test and live differ only by the backends in your config (simulated `mock` backends for test, real endpoints for live).

## Content type

Requests with a body use `Content-Type: application/json`. Responses are JSON except `/llms.txt`, `/llms-full.txt` and `/metrics`, which are `text/plain`.

## Streaming

Streaming responses are not supported yet. Omit `stream` or set it to `false`; `stream: true` is rejected with `400 invalid_request`.

## Response codes

| Code | Meaning |
|---|---|
| 200 | Success |
| 400 | Invalid request |
| 401 | Unauthorized |
| 404 | Not found |
| 429 | Rate limited |
| 502 | Upstream error |
| 503 | No capacity |

Every error body has the same shape: `{"error": {"code": "...", "type": "docroute_error", "message": "..."}}`. See [Errors](errors.md).

## Endpoints

| Method | Path | Summary |
|---|---|---|
| POST | [/v1/chat/completions](endpoints/chat_completions.md) | Create a chat completion |
| GET | [/v1/models](endpoints/list_models.md) | List models |
| POST | [/v1/docs/ask](endpoints/docs_ask.md) | Ask the documentation |
| POST | [/v1/routing/explain](endpoints/explain_routing.md) | Explain a routing decision |
| GET | [/llms.txt](endpoints/docs_llms.md) | Documentation index for AI agents |
| GET | [/llms-full.txt](endpoints/docs_llms_full.md) | Full documentation as one file |
| GET | [/openapi.json](endpoints/openapi.md) | OpenAPI document |
| GET | [/healthz](endpoints/health.md) | Health and replica readiness |
| GET | [/metrics](endpoints/metrics.md) | Prometheus metrics |

## Next steps

[Authentication](authentication.md).
