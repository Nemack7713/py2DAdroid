# DocRoute: design notes

DocRoute merges two freeCodeCamp articles that look unrelated (one about documentation, one about GPU inference routing) into one project where each half fixes a weakness of the other.

- **Article A**: [How to Build API Documentation From Scratch: A Roadmap for Technical Writers](https://www.freecodecamp.org/news/how-to-build-api-documentation-from-scratch-roadmap/), Gloria Tejuosho
- **Article B**: [How to Build an LLM Traffic-Aware AI Inference Platform on Kubernetes with Prefix-Cache Aware Routing and OpenRouter Fallback](https://www.freecodecamp.org/news/how-to-build-an-llm-traffic-aware-ai-inference-platform-on-kubernetes-with-prefix-cache-aware-routing-and-openrouter-fallback), Shubham Katara

## What each article contributes

| | Article A: API docs | Article B: inference platform |
|---|---|---|
| Core idea | A roadmap: plan around users and goals, then intro, auth, errors, rate limits, pagination, and six-part endpoint pages; keep docs in sync with code; make docs consumable by AI agents (self-contained pages, markdown, `llms.txt`, test with realistic questions). | One OpenAI-compatible endpoint where the `model` field in the body picks a backend pool; an endpoint picker scores replicas (queue depth, free KV cache, prefix-cache match; example weights 2/2/3) and returns the best one; priority groups evict a failing local pool and replay the request on a cloud API. |
| Weak spot | Docs drift from reality; nobody checks that the examples still work; "optimise for AI agents" is advice, not a mechanism. | The system is hard to learn and operate: error behaviour, fallback semantics and cache caveats live in the author's head and in logs. Its best-case workload (a big shared prefix) has to come from somewhere. |

## The symbiosis

Each half supplies what the other lacks.

| Direction | Mechanism in DocRoute |
|---|---|
| **Docs become the router's ideal workload** | `POST /v1/docs/ask` prefixes every prompt with the full `llms-full.txt`. Thousands of questions share one ~10k-token prefix: exactly what prefix-affinity routing exploits. A start-up warm-up request keeps the prefix resident on every replica. |
| **Router makes "docs for AI agents" real** | Article A says to serve markdown and `llms.txt`; here the same gateway serves them *and* answers questions over them from a warm cache, so the agent-friendly docs are cheap to use. |
| **Code is the docs' source of truth** | One registry (`spec.py`) defines the endpoints, errors and limits. The gateway builds its routes from it, `openapi.json` is derived from it, and the docs pages are rendered from it. Numbers (weights, eviction window, rate limits) are read from `defaults.py`, so prose cannot go stale. |
| **Docs are tested against the router** | Contract tests execute every documented example against the live gateway and compare response shapes. `docs check` fails CI on drift, missing endpoint sections, undocumented error codes or dead links. |
| **Docs QA tests the docs *and* the router** | `docroute eval` asks 12 realistic questions through the gateway (article A: "test with AI tools using realistic user questions"). Failures reveal unclear docs; the prefix-match ratio during the run reveals whether routing is reusing the cache. |
| **Production feeds the docs** | `docs build --observed-metrics <url>` adds the error codes your gateway actually returned to the Errors page (article A: document real edge-case errors, not just generic codes). |
| **Router self-explains** | `POST /v1/routing/explain` shows per-replica scores without side effects; response headers say which group, replica and prefix match served each request. This makes the caveats in article B (best-effort affinity, silent fallback) observable, and documentable. |

```mermaid
flowchart LR
  subgraph code[Single source of truth]
    S[spec.py + defaults.py]
  end
  S -->|routes| G[Gateway: auth, rate limit, body-based model routing]
  S -->|render| D[docs-site: guides + reference + llms.txt + openapi.json]
  D -->|llms-full.txt = shared prompt prefix| A[/v1/docs/ask/]
  A --> G
  G --> P[Picker: queue 2 / kv 2 / prefix 3]
  P --> L[local group replicas]
  G -. retryable failure: evict 15 s, replay .-> C[cloud group]
  G -->|/metrics errors| O[observed errors]
  O --> D
  D -->|contract tests + drift check + eval| CI[CI]
  G --> CI
```

## Decisions

- **Starlette, not FastAPI.** FastAPI and httpx were not installed and the build environment had no network, so the gateway uses Starlette and uvicorn. This turned out to suit the idea: with no framework generating OpenAPI from handlers, the explicit registry is the single source of truth, and a startup check fails if a spec endpoint has no handler.
- **Router-side prefix index.** Like article B's endpoint picker, the gateway hashes prompt chunks and remembers which replica received them. Hashes are chained, so a match implies the whole leading prefix matched; eviction trims tails first. This works against backends that expose no cache metrics (for example llama.cpp on an Android device).
- **Same scorer vocabulary as the Gateway API Inference Extension** (queue, KV-cache utilisation, prefix-cache; each graded 0 to 1, weighted, summed). The picker is a small stand-in; the design leaves room to put a real endpoint picker in its place.
- **Fail open.** If scoring raises, the request goes to the least-queued replica rather than failing.
- **Replicas are simulated by default** (`MockReplica`: own prefix cache, latency model where only uncached tokens cost prefill). The replica's cache is independent of the router's index, so benchmark hit rates measure what the replica actually held, not what the router believed.

## What building it revealed

1. **A big shared docs prefix competes with chat for KV cache.** In the benchmark, when replica cache is barely larger than the docs prefix (600 chunks vs ~620), chat cache hits drop to 0% for *every* policy. Giving the docs their own pool fixes it (benchmark `--isolate`: chat hit 0% -> 75% at 600 chunks) and is now the default config, at the price of fewer replicas for chat. This is a real cost of the merger, not hidden by it.
2. **Docs-ask gains from routing are mostly cold-start savings.** After warm-up every replica holds the prefix, so every policy hits ~93%. Prefix-aware routing only pulls ahead (98%) when caches are roomy; when a replica is nearly full the KV scorer rightly steers work away from it, which also steers away from the warm replica.
3. **The eval loop found a real doc gap.** Streaming support was only mentioned in passing; no page stated it. A dedicated "Streaming" section was added.
4. **A contract/lint test found a doc bug.** The documented example of `/llms-full.txt` contained the literal page-marker syntax and planted a fake marker inside the file it describes.

## Not done / known limits

- No streaming (`stream: true` is a documented 400).
- Real-backend support (`kind: openai`) is tested over sockets against a local fake server only (`tests/test_real_backend.py`); no live Qwen4, llama.cpp, vLLM or OpenRouter was available. See docs/ANDROID.md. Queue depth is the router's own in-flight count; vLLM/GPU metrics are not scraped (KV utilisation reads 0 for real backends, so only queue and prefix scorers discriminate).
- The tokenizer is an approximation used only for chunking.
- The mock model answers docs questions by keyword retrieval over the docs. A passing eval with it is a plumbing and doc-coverage check, not a measure of answer quality.
- `deploy/k8s.yaml` and the GitHub Actions workflows were written but not run (no cluster, no GitHub runner).
- Prefix index is in gateway memory: lost on restart, and per-instance if you run several gateways.
- Qwen4-35B-A3B mixes linear-attention (Gated DeltaNet) and sparse-attention layers and thinks by default. Whether backends reuse cached prefixes for it, and how reasoning effort is set, are unverified; both are on the measure-first list in docs/ANDROID.md.
