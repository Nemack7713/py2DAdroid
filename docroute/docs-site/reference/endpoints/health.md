# Health and replica readiness

`GET /healthz`

## HTTP method

`GET`

## Description

Reports, per model and group, how many replicas are ready and whether the group is currently evicted.

## Headers

No request headers are required.

## Parameters

This endpoint takes no parameters.

## Request examples

**curl**

```bash
curl -s http://localhost:8080/healthz
```

**Python**

```python
import requests

resp = requests.get("http://localhost:8080/healthz", timeout=60)
print(resp.status_code, resp.text)
```

**JavaScript**

```javascript
const resp = await fetch("http://localhost:8080/healthz", { method: "GET" });
console.log(resp.status, await resp.text());
```

## Responses

### Success

`200`: Readiness per model and group.

```json
{
  "status": "ok",
  "models": {
    "qwen4-35b-a3b": {
      "groups": [
        {
          "name": "local",
          "ready_pods": 2,
          "total_pods": 2,
          "evicted": false
        }
      ]
    }
  }
}
```

### Failure

None beyond the errors in [Errors](../errors.md).
