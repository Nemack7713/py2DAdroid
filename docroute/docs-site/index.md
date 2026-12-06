# DocRoute

DocRoute is an OpenAI-compatible LLM gateway that sends each request to the replica most likely to already hold its prompt prefix in KV cache, falls back to a cloud API when local capacity is gone, and generates this documentation from the code that defines its API.

## The problem it solves

- A round-robin load balancer ignores which replica already processed a conversation, so every turn recomputes the prompt prefill and time to first token suffers.
- Hand-written API docs drift from the API they describe.

## How it works

1. You call one endpoint, `POST /v1/chat/completions`, and choose the backend with the `model` field in the body.
2. Inside a backend group the router scores each replica from 0 to 1 on three scorers and adds the weighted scores: queue depth (weight 2), free KV cache (weight 2), prompt-prefix match (weight 3). The highest total wins.
3. If a group fails with a retryable error, it is skipped for 15 seconds and the request is replayed on the next group.
4. The documentation you are reading is built from the endpoint registry, and its full text is the shared prefix of every `POST /v1/docs/ask` request, so asking the docs is itself a prefix-cache workload.

## Who this is for

- **Application developers** calling an OpenAI-style API: start with the [Quickstart](quickstart.md).
- **Platform operators** running replicas: read [Prefix-cache routing](guides/prefix-cache-routing.md) and [Fallback](guides/fallback.md).
- **Documentation maintainers**: read [Keeping docs accurate](guides/keeping-docs-accurate.md).

## Next steps

Run the [Quickstart](quickstart.md), then browse the API reference starting at [Introduction](reference/introduction.md).
