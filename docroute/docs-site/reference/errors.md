# Errors

Every error returns `{"error": {"code": "<code>", "type": "docroute_error", "message": "<detail>"}}`. Switch on `code`, not on `message`.

| Code | HTTP status | Cause | Fix |
|---|---|---|---|
| `invalid_request` | 400 | The body is not valid JSON, `model` or `messages` is missing, a message role is not `system`, `user` or `assistant`, `messages` is empty, or `stream` is `true`. | Fix the request body. Streaming is not supported yet: omit `stream` or set it to `false`. |
| `unauthorized` | 401 | The `Authorization` header is missing, is not a `Bearer` token, or the key is unknown. | Send `Authorization: Bearer <key>` with a key your operator listed in `DOCROUTE_API_KEYS`. |
| `model_not_found` | 404 | `model` does not match any configured model. Names are case-sensitive. | Call `GET /v1/models` and copy an `id` exactly. |
| `docs_unavailable` | 404 | The gateway has no built documentation site to serve or ground answers on. | Run `python -m docroute docs build` and restart, or point `docs_dir` at a built site. |
| `rate_limited` | 429 | You exceeded the per-minute limit for this endpoint. | Wait for the number of seconds in the `Retry-After` header, then retry. |
| `upstream_error` | 502 | A backend rejected the request with a non-retryable status (for example HTTP 401 because the cloud API key environment variable is not set, or HTTP 400 because the prompt exceeds that backend's context window). Retryable failures are handled by fallback instead. | Check the message for the backend's status, then fix the operator-side key or the prompt size. |
| `no_capacity` | 503 | Every backend group for this model is evicted or has no ready replicas. | Retry after the number of seconds in `Retry-After`. Operators: check replica readiness. |

## Edge cases that are not errors

- **Silent fallback.** If your local group fails, the request that finds out is retried on the next group and you receive `200`. Look at the `x-docroute-group` response header. See [Fallback](../guides/fallback.md).
- **Cold start.** After a gateway restart the prefix index is empty, so `x-docroute-prefix-match` is `0/n` until traffic repeats.
- **Retry-After.** `429 rate_limited` and `503 no_capacity` include a `Retry-After` header in whole seconds.
