> The app-based setup is now the primary path: see [ANDROID_APP.md](ANDROID_APP.md). This page covers the Termux topologies.

# Running DocRoute with Qwen4-35B-A3B on Android 15

Qwen4-35B-A3B replaces Ollama. Everything below is a setup plan, **not tested on a device**: I had no phone, no model file and no network from the build environment. Facts about the model come from release coverage (links at the end); items marked **unverified** need you to check them.

## What the model is (and what that means for a phone)

- Mixture-of-experts: 35B total parameters, about 3B active per token, 1M-token native context, text and image input, Apache 2.0 weights.
- Thinking is **on by default**. Reasoning tokens spend your `max_tokens` budget before the answer starts.
- Weights are on Hugging Face as `Qwen/Qwen4-35B-A3B` and an FP8 build `Qwen/Qwen4-35B-A3B-FP8`. Day-one llama.cpp support was reported. **Unverified:** whether a ready-made Qwen4 GGUF exists yet and which quants. Search Hugging Face for "Qwen4-35B-A3B GGUF".
- "3B active" makes each token cheap, but **all experts must still be in memory**. Qwen4 also has a large (reported ~20B-parameter) n-gram embedding table. **Unverified:** the real memory footprint. Use the GGUF file size as the lower bound for RAM, then add KV cache and Android's own usage. If the file is larger than the phone's free RAM, do not run it on the phone.

## Pick a topology

| Topology | When | Config |
|---|---|---|
| **A. Phone = gateway, model on a LAN PC/server** | Phone RAM is too small (most likely for a 35B model) | `local` endpoint = `http://<pc-ip>:8081/v1` |
| **B. Phone runs everything** | Only if the GGUF fits in free RAM | `local` endpoint = `http://127.0.0.1:8081/v1` |
| **C. Cloud only** | No local host at all | Delete the `local` group; keep `openrouter` |

In A and B the cloud group is a fallback: if local is down or overloaded, requests are replayed on OpenRouter (`x-docroute-group` says which answered).

## Steps

1. **Serve the model with llama.cpp** on the host (PC, or Termux for topology B). Build from source: `git clone https://github.com/ggerganov/llama.cpp.git && cd llama.cpp && cmake -B build && cmake --build build -j --target llama-server`. Then start it with a model file and a modest context, for example `./build/bin/llama-server -m <qwen4 gguf> -c 32768 --host 0.0.0.0 --port 8081`, or let it fetch one with `-hf <repo>:<quant>`. Start small on context; the default window uses a lot of memory.
2. **Install DocRoute on the phone** in Termux: `pkg install python`, then `pip install starlette uvicorn pyyaml`. **Unverified on-device:** if `pyyaml` fails to build, install a compiler (`pkg install clang`) and retry.
3. **Get an OpenRouter key** and the exact Qwen4-35B-A3B model id from its page on openrouter.ai. Release coverage says it was listed on 4 Dec 2026 but did not give the id, so the config uses a `REPLACE_OPENROUTER_SLUG` placeholder.
4. **Edit `config/backends.android.yaml`**: fill every `REPLACE_*`. The gateway refuses to start while any remain.
5. **Build docs and start**: `python -m docroute docs build`, then `export OPENROUTER_API_KEY=...`, `export DOCROUTE_CONFIG=config/backends.android.yaml`, `python -m docroute serve`.
6. **Check**: `curl -s localhost:8080/healthz`, then a chat request with `-i` and read the `x-docroute-*` headers and `usage.cached_tokens`.

## Android 15 notes

- Android can kill background child processes of Termux. If `llama-server` or the gateway dies when the screen is off, run `termux-wake-lock` and look in Developer options for a setting named like "Disable child process restrictions" (the name varies by vendor). **Unverified on your device.**
- Thermal throttling and battery: a 35B model on a phone SoC will be slow and hot. Prefer topology A unless you have measured otherwise.

## Things to measure before trusting it

1. **Does prefix reuse actually happen?** Qwen4 mixes Gated DeltaNet linear-attention layers with sparse-attention layers. Servers handle prefix reuse on such hybrid models differently from pure transformers. Send the same long conversation twice and compare `usage.cached_tokens`. If it stays 0, prefix-aware routing buys you nothing for that backend (you still get fallback and docs).
2. **Is the answer arriving?** If `choices[0].message.content` is empty or cut short, raise `docs_max_tokens` or the request's `max_tokens`, or lower reasoning effort.
3. **Reasoning control.** The model card reportedly accepts a `reasoning_effort` setting (xhigh, high, low, off). Whether llama-server or OpenRouter accept it under that name or need a different field is **unverified**. Put whatever your backend documents under `extra_body` for the group, for example `extra_body: {reasoning_effort: low}`, and check the effect. The reported caveat: lower effort can make multi-turn agent work slower overall because failed turns are retried.
4. **Docs warm-up is off** in this config. Pushing ~10k tokens of docs through a 35B model at start-up is slow on weak hardware. Turn `warm_docs` on only if you measure it as acceptable.
5. **Cloud pricing.** Coverage reported $0.06 per million input and $0.36 per million output tokens on OpenRouter; check the live price. The docs prompt is ~10k tokens per question, so `docs/ask` on the cloud group costs about 0.06 cents per question at that rate, before output.

## Sources

- [Alibaba's Qwen releases Qwen4-35B-A3B (The Standard)](https://www.thestandard.com.hk/innovation/article/350498/Alibabas-Qwen-releasesQwen4-35B-A3B)
- [Qwen4-35B-A3B release (Pandaily)](https://pandaily.com/qwen4-35b-a3b-open-weights)
- [Qwen4-35B-A3B: The First Open-Weight Qwen4 Model (CellCog)](https://cellcog.ai/blog/qwen4-35b-a3b/)
