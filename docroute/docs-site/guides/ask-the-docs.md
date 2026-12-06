# Ask the docs

`POST /v1/docs/ask` answers questions about DocRoute using this documentation as context.

## Prerequisites

- A built docs site (`python -m docroute docs build`) available to the gateway through `docs_dir`.
- A model configured as `docs_model`.

## Steps

1. Send `{"question": "..."}` to `POST /v1/docs/ask`.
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
- Rate limit: 20 requests per minute.

## Next steps

[Keeping docs accurate](keeping-docs-accurate.md).
