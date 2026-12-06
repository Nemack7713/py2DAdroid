# OpenAPI document

`GET /openapi.json`

## HTTP method

`GET`

## Description

The machine-readable API description. It is generated from the same registry the gateway routes from.

## Headers

No request headers are required.

## Parameters

This endpoint takes no parameters.

## Request examples

**curl**

```bash
curl -s http://localhost:8080/openapi.json
```

**Python**

```python
import requests

resp = requests.get("http://localhost:8080/openapi.json", timeout=60)
print(resp.status_code, resp.text)
```

**JavaScript**

```javascript
const resp = await fetch("http://localhost:8080/openapi.json", { method: "GET" });
console.log(resp.status, await resp.text());
```

## Responses

### Success

`200`: OpenAPI 3.1 JSON.

```json
{
  "openapi": "3.1.0",
  "info": {
    "title": "DocRoute",
    "version": "0.1.0"
  },
  "paths": {}
}
```

### Failure

None beyond the errors in [Errors](../errors.md).
