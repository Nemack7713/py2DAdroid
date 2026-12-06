# Rate limits

Limits are per endpoint and per client (API key, or client address when authentication is disabled), in requests per minute.

| Endpoint | Limit per minute |
|---|---|
| `POST /v1/chat/completions` | 60 |
| `GET /v1/models` | none |
| `POST /v1/docs/ask` | 20 |
| `POST /v1/routing/explain` | 30 |
| `GET /llms.txt` | none |
| `GET /llms-full.txt` | none |
| `GET /openapi.json` | none |
| `GET /healthz` | none |
| `GET /metrics` | none |

## How the limit works

Each client has a token bucket per endpoint. The bucket holds as many tokens as the limit and refills continuously, so a burst up to the limit is allowed and capacity returns smoothly rather than all at once on the minute.

## When you hit it

The response is `429` with error code `rate_limited` and a `Retry-After` header holding the number of seconds until one request is allowed again. Wait that long, then retry. Do not retry immediately in a loop.

## Limitations

Operators cannot change these numbers in the config; they are defined with the API. Counters live in gateway memory and reset on restart.
