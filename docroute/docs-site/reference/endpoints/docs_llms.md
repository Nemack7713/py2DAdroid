# Documentation index for AI agents

`GET /llms.txt`

## HTTP method

`GET`

## Description

A short markdown index of every documentation page, following the llms.txt convention.

## Headers

No request headers are required.

## Parameters

This endpoint takes no parameters.

## Request examples

**curl**

```bash
curl -s http://localhost:8080/llms.txt
```

**Python**

```python
import requests

resp = requests.get("http://localhost:8080/llms.txt", timeout=60)
print(resp.status_code, resp.text)
```

**JavaScript**

```javascript
const resp = await fetch("http://localhost:8080/llms.txt", { method: "GET" });
console.log(resp.status, await resp.text());
```

## Responses

### Success

`200`: Markdown index.

```text
# DocRoute
> ...
```

### Failure

| Status | Error code | When |
|---|---|---|
| 404 | `docs_unavailable` | The gateway has no built documentation site to serve or ground answers on. |

Example (`404`):

```json
{
  "error": {
    "code": "docs_unavailable",
    "type": "docroute_error",
    "message": "Run `python -m docroute docs build` and restart, or point `docs_dir` at a built site."
  }
}
```
