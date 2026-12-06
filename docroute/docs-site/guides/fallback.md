# Fallback

When your local replicas cannot serve a request, DocRoute replays it on the next backend group instead of returning an error.

## Prerequisites

- A model with at least two groups in the config, for example `local` then `cloud`.
- For a cloud group: an API key in the environment variable named by `api_key_env`. Keys are never read from the config file.

## Steps (what happens to one request)

1. The router tries the first group that is not evicted.
2. If the group has no ready replicas, or a replica answers HTTP 429, 502, 503 or 504, or is unreachable, the group is evicted.
3. After 200 ms the same request is replayed on the next group, with `model` rewritten to that group's `rewrite_model` if one is set.
4. The response header `x-docroute-group` names the group that answered and `x-docroute-attempts` how many were tried.

The request that discovers an outage is retried automatically, so the client sees a normal response, not a 503.

## Eviction window

A failing group is skipped for 15 seconds. Each consecutive failure doubles the window, up to 120 seconds. One success resets it. When the window ends the group is tried first again, so local capacity regains priority as soon as replicas are ready.

If every group is evicted, the response is `503 no_capacity` with a `Retry-After` header.

## Limitations

- Fallback can change the model, its context window and its latency, and the cloud group has no warm cache for your prefix. Check `x-docroute-group` if that matters.
- Non-retryable backend errors (for example HTTP 400 or 401) are not retried: they become `502 upstream_error`.
- Fallback applies to non-streaming requests only, because streaming is not supported.

## Next steps

See every error in [Errors](../reference/errors.md).
