# Prometheus metrics

`GET /metrics`

## HTTP method

`GET`

## Description

Request, fallback, error and prefix-match counters plus per-replica queue depth, in Prometheus text format.

## Headers

No request headers are required.

## Parameters

This endpoint takes no parameters.

## Request examples

**curl**

```bash
curl -s http://localhost:8080/metrics
```

**Python**

```python
import requests

resp = requests.get("http://localhost:8080/metrics", timeout=60)
print(resp.status_code, resp.text)
```

**JavaScript**

```javascript
const resp = await fetch("http://localhost:8080/metrics", { method: "GET" });
console.log(resp.status, await resp.text());
```

## Responses

### Success

`200`: Prometheus exposition text.

```text
# TYPE docroute_requests_total counter

```

### Failure

None beyond the errors in [Errors](../errors.md).
