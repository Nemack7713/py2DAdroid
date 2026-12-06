# Full documentation as one file

`GET /llms-full.txt`

## HTTP method

`GET`

## Description

Every documentation page concatenated in a stable order. This exact text is the shared prefix used by `POST /v1/docs/ask`.

## Headers

No request headers are required.

## Parameters

This endpoint takes no parameters.

## Request examples

**curl**

```bash
curl -s http://localhost:8080/llms-full.txt
```

**Python**

```python
import requests

resp = requests.get("http://localhost:8080/llms-full.txt", timeout=60)
print(resp.status_code, resp.text)
```

**JavaScript**

```javascript
const resp = await fetch("http://localhost:8080/llms-full.txt", { method: "GET" });
console.log(resp.status, await resp.text());
```

## Responses

### Success

`200`: Markdown text.

```text
# DocRoute documentation (full text)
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
