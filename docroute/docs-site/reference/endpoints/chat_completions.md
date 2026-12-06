# Create a chat completion

`POST /v1/chat/completions`

## HTTP method

`POST`

## Description

OpenAI-compatible chat completion. The router reads `model` from the body, picks the backend group by priority, then picks a replica inside the group by queue depth, KV-cache utilisation and prompt-prefix match. The response headers say where the request went.

Rate limit: 60 requests per minute. See [Rate limits](../rate-limits.md).

## Headers

| Header | Required | Value |
|---|---|---|
| `Authorization` | yes (when the operator enabled keys) | `Bearer <key>`. See [Authentication](../authentication.md). |
| `Content-Type` | yes | `application/json` |

## Parameters

| Name | In | Type | Required | Description | How to get a value |
|---|---|---|---|---|---|
| `model` | body | string | yes | The model to run. The body field, not the URL, selects the backend pool. | Call `GET /v1/models` and use an `id` from the response. |
| `messages` | body | array of {role, content} | yes | The conversation. Put stable content (system prompt, shared documents) FIRST and the changing part last: the router matches prompt prefixes to reuse a replica's KV cache. | Build it in your application. Resend the full history each turn so later turns share a prefix. |
| `max_tokens` | body | integer | no | Maximum tokens to generate. Defaults to 256. | Choose any positive integer. |
| `temperature` | body | number | no | Sampling temperature, passed through to the backend. | Choose a number from 0 to 2. |
| `stream` | body | boolean | no | Must be `false` or omitted. Streaming is not supported yet. | Omit it. |

## Request examples

**curl**

```bash
curl -s -X POST http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer $DOCROUTE_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "qwen4-35b-a3b", "messages": [{"role": "system", "content": "You are a concise assistant."}, {"role": "user", "content": "Say hello in five words."}], "max_tokens": 64}'
```

**Python**

```python
import os
import requests

resp = requests.post("http://localhost:8080/v1/chat/completions", headers={"Authorization": "Bearer " + os.environ["DOCROUTE_API_KEY"]}, json={'model': 'qwen4-35b-a3b',
     'messages': [{'role': 'system',
                   'content': 'You are a concise assistant.'},
                  {'role': 'user',
                   'content': 'Say hello in five words.'}],
     'max_tokens': 64}, timeout=60)
print(resp.status_code, resp.text)
```

**JavaScript**

```javascript
const resp = await fetch("http://localhost:8080/v1/chat/completions", { method: "POST", headers: { Authorization: `Bearer ${process.env.DOCROUTE_API_KEY}`, "Content-Type": "application/json" }, body: JSON.stringify({"model": "qwen4-35b-a3b", "messages": [{"role": "system", "content": "You are a concise assistant."}, {"role": "user", "content": "Say hello in five words."}], "max_tokens": 64}) });
console.log(resp.status, await resp.text());
```

## Responses

### Success

`200`: The completion. Headers: `x-docroute-group`, `x-docroute-pod`, `x-docroute-prefix-match` (matched/total chunks), `x-docroute-attempts`.

```json
{
  "id": "chatcmpl-0123456789ab",
  "object": "chat.completion",
  "model": "qwen4-35b-a3b",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "Hello there, friend, welcome!"
      },
      "finish_reason": "stop"
    }
  ],
  "usage": {
    "prompt_tokens": 24,
    "completion_tokens": 9,
    "total_tokens": 33,
    "cached_tokens": 16
  }
}
```

### Failure

| Status | Error code | When |
|---|---|---|
| 400 | `invalid_request` | The body is not valid JSON, `model` or `messages` is missing, a message role is not `system`, `user` or `assistant`, `messages` is empty, or `stream` is `true`. |
| 401 | `unauthorized` | The `Authorization` header is missing, is not a `Bearer` token, or the key is unknown. |
| 404 | `model_not_found` | `model` does not match any configured model. |
| 429 | `rate_limited` | You exceeded the per-minute limit for this endpoint. |
| 502 | `upstream_error` | A backend rejected the request with a non-retryable status (for example HTTP 401 because the cloud API key environment variable is not set, or HTTP 400 because the prompt exceeds that backend's context window). |
| 503 | `no_capacity` | Every backend group for this model is evicted or has no ready replicas. |

Example (`400`):

```json
{
  "error": {
    "code": "invalid_request",
    "type": "docroute_error",
    "message": "Fix the request body. Streaming is not supported yet: omit `stream` or set it to `false`."
  }
}
```

## Limitations

- Non-streaming only.
- If a retryable failure forces fallback to a lower-priority group, the answer may come from a different model with a different context window and no warm cache. Check `x-docroute-group`.
