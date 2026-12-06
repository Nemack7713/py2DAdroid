# DocRoute

A prefix-cache-aware LLM gateway whose documentation is generated from, tested against, and served by the gateway itself.

It merges two ideas: **routing requests to the replica that already holds their prompt prefix** (with cloud fallback), and **docs-as-code API documentation built for humans and AI agents**. See [docs/DESIGN.md](docs/DESIGN.md) for how they feed each other and what building it revealed.

## Try it (no GPU, no network)

Needs Python 3.11+ with `starlette`, `uvicorn`, `pyyaml` (and `pytest` for tests).

```bash
export PYTHONPATH=src
python -m docroute docs build        # render docs-site/ from the registry
python -m docroute serve             # http://127.0.0.1:8080, simulated replicas

curl -si localhost:8080/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"qwen4-35b-a3b","messages":[{"role":"user","content":"hello"}]}'   # see x-docroute-* headers
curl -s localhost:8080/v1/docs/ask -H 'Content-Type: application/json' \
  -d '{"question":"How long is a failing backend group skipped?"}'
```

| Command | What it does |
|---|---|
| `python -m docroute docs build [--observed-metrics URL]` | Render the docs site; optionally add errors seen in production |
| `python -m docroute docs check` | Fail on drift, missing sections, undocumented errors, dead links |
| `python -m docroute eval` | Ask 12 realistic questions through the gateway, score the answers |
| `python -m docroute bench [--cache-chunks N]` | Compare routing policies on simulated traffic |
| `python -m pytest` | 71 tests incl. contract tests for every documented example and wire tests of the real-backend path |

## Real backends: Qwen4-35B-A3B on Android 15

Qwen4-35B-A3B (35B total / 3B active, 1M context, Apache 2.0) is the target model, served by llama.cpp `llama-server` (vLLM also works), with OpenRouter as the cloud fallback. Use `config/backends.android.yaml` and follow **[docs/ANDROID.md](docs/ANDROID.md)**: three topologies (phone as gateway with the model on a LAN host, everything on the phone, or cloud only), Termux steps, and what to measure. The gateway refuses to start while any `REPLACE_*` placeholder is left in the config.

The wire handling (payload, auth header, usage parsing, `extra_body`, 429/400/504 mapping, fallback) is tested over real sockets against a local fake OpenAI-compatible server. **Nothing has been run against a real Qwen4 server, llama.cpp, vLLM or OpenRouter, and nothing on a phone.** A 35B model's memory footprint on-device is unverified.

## Benchmark (simulated)

4 replicas, 11 multi-turn chat sessions interleaved with 60 docs-ask requests sharing a ~10k-token prefix, seed 7. Replica caches are simulated and independent of the router's index; latency counts only uncached prompt tokens. This demonstrates the mechanism, not GPU performance.

Per-replica cache = 900 chunks (14.4k tokens), roomy enough for chat + docs prefix:

| policy | chat cache hit | chat mean TTFT ms | docs cache hit | docs mean TTFT ms |
|---|---|---|---|---|
| round_robin | 34.6% | 312 | 93.2% | 639 |
| random | 32.7% | 333 | 93.2% | 651 |
| least_queue | 38.0% | 299 | 93.2% | 638 |
| **prefix_aware** | **75.1%** | **157** | 93.2% | 637 |

Cache pressure changes the story, so don't read one table in isolation:

- **600 chunks** (barely larger than the docs prefix): chat hit rate is **0% for every policy**. The docs prefix evicts chat. With `--isolate` (same 4 replicas split into a chat pool and a docs pool) chat recovers to **75.1%** (prefix_aware) and docs rises to 93.5%. The default config now uses a dedicated docs pool.
- **Isolation has a price:** at 900 chunks, isolated chat has only 2 replicas, so its mean TTFT is 212 ms vs 157 ms shared. Isolate when the docs prefix is large relative to replica cache; otherwise share.
- **4096 chunks** (roomy): prefix_aware also wins on docs, 98.3% hit and 259 ms vs ~93% and ~640 ms.

## Layout

```
src/docroute/
  spec.py            endpoint + error registry: single source of truth
  defaults.py        weights, eviction window, ... (read by router AND docs)
  picker.py          queue / kv / prefix scorers, weighted sum, fail-open
  fallback.py        priority groups, eviction + backoff, retry, warm-up
  gateway.py         Starlette app: auth, rate limits, body-based model routing
  docgen/            docs renderer + drift/lint checks
  ask.py             docs -> stable prompt prefix
  evals.py bench.py  docs QA eval, routing benchmark
config/ evals/ tests/ docs-site/ (generated, committed)  deploy/  .github/workflows/
```

## Not validated here

`deploy/k8s.yaml`, `deploy/Dockerfile` and the GitHub Actions workflows were written but not run. See DESIGN.md for the full list of limits.


## Android app (new)

DocRoute now ships as an Android app that hosts the gateway and downloads the model *after* install:
see [docs/ANDROID_APP.md](docs/ANDROID_APP.md). Layout: `src/` Python gateway (also the Chaquopy source dir),
`android/` the app, `catalog/` the model catalog, `plugins/analysis/` the one carried-over piece of the uploaded
suite, `scripts/` build/sign/install and llama-server cross-compile. The Kotlin code has not been compiled yet.
