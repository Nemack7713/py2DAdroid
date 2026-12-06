# Explain a routing decision

`POST /v1/routing/explain`

## HTTP method

`POST`

## Description

Scores every replica for a request exactly as `POST /v1/chat/completions` would, but sends nothing to any backend and records nothing in the prefix index.

Rate limit: 30 requests per minute. See [Rate limits](../rate-limits.md).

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

## Request examples

**curl**

```bash
curl -s -X POST http://localhost:8080/v1/routing/explain \
  -H "Authorization: Bearer $DOCROUTE_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "qwen4-35b-a3b", "messages": [{"role": "system", "content": "You are a concise assistant."}, {"role": "user", "content": "Say hello in five words."}]}'
```

**Python**

```python
import os
import requests

resp = requests.post("http://localhost:8080/v1/routing/explain", headers={"Authorization": "Bearer " + os.environ["DOCROUTE_API_KEY"]}, json={'model': 'qwen4-35b-a3b',
     'messages': [{'role': 'system',
                   'content': 'You are a concise assistant.'},
                  {'role': 'user',
                   'content': 'Say hello in five words.'}]}, timeout=60)
print(resp.status_code, resp.text)
```

**JavaScript**

```javascript
const resp = await fetch("http://localhost:8080/v1/routing/explain", { method: "POST", headers: { Authorization: `Bearer ${process.env.DOCROUTE_API_KEY}`, "Content-Type": "application/json" }, body: JSON.stringify({"model": "qwen4-35b-a3b", "messages": [{"role": "system", "content": "You are a concise assistant."}, {"role": "user", "content": "Say hello in five words."}]}) });
console.log(resp.status, await resp.text());
```

## Responses

### Success

`200`: Per-group, per-replica scores.

```json
{
  "model": "qwen4-35b-a3b",
  "prompt_chunks": 2,
  "groups": [
    {
      "name": "local",
      "evicted": false,
      "chosen": "local-0",
      "pods": [
        {
          "id": "local-0",
          "queue_depth": 0,
          "kv_util": 0.0,
          "prefix_match_chunks": 0,
          "score": 4.0
        }
      ]
    }
  ]
}
```

### Failure

| Status | Error code | When |
|---|---|---|
| 400 | `invalid_request` | The body is not valid JSON, `model` or `messages` is missing, a message role is not `system`, `user` or `assistant`, `messages` is empty, or `stream` is `true`. |
| 401 | `unauthorized` | The `Authorization` header is missing, is not a `Bearer` token, or the key is unknown. |
| 404 | `model_not_found` | `model` does not match any configured model. |
| 429 | `rate_limited` | You exceeded the per-minute limit for this endpoint. |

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
