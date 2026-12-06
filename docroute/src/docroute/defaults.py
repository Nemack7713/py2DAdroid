"""Constants shared by the router AND the docs generator.

The docs generator reads these values, so a number in the docs can never
disagree with the number the router actually uses.
"""

CHUNK_TOKENS = 16  # prefix-hash chunk size, in (approximate) tokens
SCORER_WEIGHTS = {"queue": 2.0, "kv": 2.0, "prefix": 3.0}
EVICT_BASE_S = 15.0  # how long a failing backend group is skipped
EVICT_MAX_S = 120.0  # backoff ceiling on repeated failures
RETRY_DELAY_S = 0.2  # pause before replaying a failed request on the next group
RETRYABLE_STATUS = (429, 502, 503, 504)
DEFAULT_MAX_TOKENS = 256
BASE_URL = "http://localhost:8080"
