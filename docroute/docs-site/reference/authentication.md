# Authentication

Send an API key as a bearer token: `Authorization: Bearer <key>`.

## Get a key

Keys are not issued by an endpoint. The operator lists them, comma-separated, in the `DOCROUTE_API_KEYS` environment variable (or `api_keys` in the config) before starting the gateway. Ask your operator.

## Steps

1. Export the key: `export DOCROUTE_API_KEY=<key>`
2. Send it on every request that needs authentication: `curl -H "Authorization: Bearer $DOCROUTE_API_KEY" ...`

## Which endpoints need a key

| Endpoint | Key required |
|---|---|
| `POST /v1/chat/completions` | yes |
| `GET /v1/models` | yes |
| `POST /v1/docs/ask` | yes |
| `POST /v1/routing/explain` | yes |
| `GET /llms.txt` | no |
| `GET /llms-full.txt` | no |
| `GET /openapi.json` | no |
| `GET /healthz` | no |
| `GET /metrics` | no |

## Edge cases

- If the operator sets no keys, authentication is disabled for every endpoint. Use this for local development only.
- A missing, malformed or unknown key returns `401 unauthorized`. Authentication is checked before rate limits and before the body is read.
- Rate limits are counted per key. With authentication disabled they are counted per client address.
