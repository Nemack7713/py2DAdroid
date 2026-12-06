# Prefix-cache routing

Requests that share a prompt prefix are sent to the replica that already holds that prefix in KV cache, unless that replica is too busy.

## Prerequisites

- A model group with two or more replicas. With one replica there is nothing to choose between.
- Backends that reuse cached prompt prefixes: vLLM with `--enable-prefix-caching`, or llama.cpp `llama-server` (it keeps a prompt cache per slot; confirm for your build). Check `usage.cached_tokens` in responses to see whether your backend really reuses the prefix.

## How a replica is chosen

1. The prompt is rendered and split into chunks of 16 tokens. Each chunk hash includes the previous one, so a hash match implies the whole leading prefix matched.
2. The router keeps, per replica, the set of chunk hashes it has sent there.
3. Each scorer grades every ready replica from 0 to 1:
   - `queue`: fewer queued requests scores higher, normalised across the group.
   - `kv`: `1 - KV cache utilisation`.
   - `prefix`: fraction of the prompt's chunks already on that replica.
4. Grades are multiplied by weights (queue 2, kv 2, prefix 3) and summed. The highest total wins; ties go to the lower queue, then the first replica.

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
