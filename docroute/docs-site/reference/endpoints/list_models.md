# List models

`GET /v1/models`

## HTTP method

`GET`

## Description

Lists every model name you can pass as `model`, with the backend groups behind each, in priority order.

## Headers

| Header | Required | Value |
|---|---|---|
| `Authorization` | yes (when the operator enabled keys) | `Bearer <key>`. See [Authentication](../authentication.md). |

## Parameters

This endpoint takes no parameters.

## Request examples

**curl**

```bash
curl -s http://localhost:8080/v1/models \
  -H "Authorization: Bearer $DOCROUTE_API_KEY"
```

**Python**

```python
import os
import requests

resp = requests.get("http://localhost:8080/v1/models", headers={"Authorization": "Bearer " + os.environ["DOCROUTE_API_KEY"]}, timeout=60)
print(resp.status_code, resp.text)
```

**JavaScript**

```javascript
const resp = await fetch("http://localhost:8080/v1/models", { method: "GET", headers: { Authorization: `Bearer ${process.env.DOCROUTE_API_KEY}` } });
console.log(resp.status, await resp.text());
```

## Responses

### Success

`200`: The model list.

```json
{
  "object": "list",
  "data": [
    {
      "id": "qwen4-35b-a3b",
      "object": "model",
      "groups": [
        "local",
        "cloud"
      ]
    }
  ]
}
```

### Failure

| Status | Error code | When |
|---|---|---|
| 401 | `unauthorized` | The `Authorization` header is missing, is not a `Bearer` token, or the key is unknown. |

Example (`401`):

```json
{
  "error": {
    "code": "unauthorized",
    "type": "docroute_error",
    "message": "Send `Authorization: Bearer <key>` with a key your operator listed in `DOCROUTE_API_KEYS`."
  }
}
```

## Limitations

- The list is not paginated; see Pagination.
