# Ask the documentation

`POST /v1/docs/ask`

## HTTP method

`POST`

## Description

Answers a question grounded in these docs. The full documentation is sent as a stable prefix of every prompt, so repeated questions reuse a warm KV cache on the replica that holds it.

Rate limit: 20 requests per minute. See [Rate limits](../rate-limits.md).

## Headers

| Header | Required | Value |
|---|---|---|
| `Authorization` | yes (when the operator enabled keys) | `Bearer <key>`. See [Authentication](../authentication.md). |
| `Content-Type` | yes | `application/json` |

## Parameters

| Name | In | Type | Required | Description | How to get a value |
|---|---|---|---|---|---|
| `question` | body | string | yes | Your question about DocRoute. | Type it. |
| `model` | body | string | no | Model to answer with. Defaults to the operator's `docs_model`. | Call `GET /v1/models`. |

## Request examples

**curl**

```bash
curl -s -X POST http://localhost:8080/v1/docs/ask \
  -H "Authorization: Bearer $DOCROUTE_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"question": "What does warm_docs do?"}'
```

**Python**

```python
import os
import requests

resp = requests.post("http://localhost:8080/v1/docs/ask", headers={"Authorization": "Bearer " + os.environ["DOCROUTE_API_KEY"]}, json={'question': 'What does warm_docs do?'}, timeout=60)
print(resp.status_code, resp.text)
```

**JavaScript**

```javascript
const resp = await fetch("http://localhost:8080/v1/docs/ask", { method: "POST", headers: { Authorization: `Bearer ${process.env.DOCROUTE_API_KEY}`, "Content-Type": "application/json" }, body: JSON.stringify({"question": "What does warm_docs do?"}) });
console.log(resp.status, await resp.text());
```

## Responses

### Success

`200`: The answer and where it was served.

```json
{
  "answer": "It sends one tiny request to every ready replica at startup so the docs prefix is already cached.",
  "routing": {
    "group": "local",
    "pod": "local-0",
    "prefix_match": "30/32",
    "attempts": 1
  },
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
| 404 | `docs_unavailable` | The gateway has no built documentation site to serve or ground answers on. |
| 429 | `rate_limited` | You exceeded the per-minute limit for this endpoint. |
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

- Answers are only as good as the model behind `docs_model`. Verify anything critical against the reference pages.
