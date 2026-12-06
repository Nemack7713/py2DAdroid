# Quickstart

Send your first request and see which replica served it, in about two minutes.

## Prerequisites

- Python 3.11 or newer with `starlette`, `uvicorn` and `pyyaml` installed.
- A checkout of the project. The default config simulates every backend, so no GPU is needed.

## Steps

1. Build the docs site (needed for the docs endpoints): `python -m docroute docs build`
2. Start the gateway: `python -m docroute serve`. It listens on http://localhost:8080.
3. List models: `curl -s http://localhost:8080/v1/models`. Copy an `id`.
4. Send a request. Add `-i` to see the routing headers.

```bash
curl -si http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model": "qwen4-35b-a3b", "messages": [{"role": "system", "content": "You are a concise assistant."}, {"role": "user", "content": "Say hello in five words."}], "max_tokens": 64}'
```

5. Send the same request again. `x-docroute-prefix-match` now shows a non-zero `matched/total`, because the router remembers which replica already saw that prefix.
6. Ask the docs: `curl -s http://localhost:8080/v1/docs/ask -H "Content-Type: application/json" -d '{"question": "What does warm_docs do?"}'`

## Limitations

- Authentication is off unless the operator sets `DOCROUTE_API_KEYS`. See [Authentication](reference/authentication.md).
- Streaming is not supported. Set `stream` to `false` or omit it.
- With the default simulated backends, answers are canned. Point `DOCROUTE_CONFIG` at real endpoints for real output.

## Next steps

Learn why the second request matched: [Prefix-cache routing](guides/prefix-cache-routing.md).
