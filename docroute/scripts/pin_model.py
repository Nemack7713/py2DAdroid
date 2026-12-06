#!/usr/bin/env python3
"""Fill size_bytes and sha256 of a catalog entry from Hugging Face's response headers.

    python3 scripts/pin_model.py qwen3.5-4b-q4km     # one entry
    python3 scripts/pin_model.py all                 # every auto-eligible entry

Hugging Face's resolve endpoint answers with X-Linked-Size and X-Linked-ETag for LFS files; the
ETag is the file's SHA-256. Nothing is downloaded. The values come from the server, not from me, and
the app re-verifies the SHA-256 after downloading, so a wrong pin fails safe (the file is discarded).
"""
import json, re, sys, urllib.request
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[1] / "catalog" / "models.json"


def headers_for(url: str) -> dict:
    import os
    req = urllib.request.Request(url, method="HEAD")
    if os.environ.get("HF_TOKEN"):  # gated repos
        req.add_header("Authorization", "Bearer " + os.environ["HF_TOKEN"])
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):  # the headers we need are on the first response
            return None
    try:
        r = urllib.request.build_opener(NoRedirect).open(req, timeout=20)
    except urllib.error.HTTPError as e:
        r = e
    return {k.lower(): v for k, v in r.headers.items()}


def pin(model: dict, h: dict) -> dict:
    size, etag = h.get("x-linked-size"), (h.get("x-linked-etag") or "").strip('"')
    if not size or not re.fullmatch(r"[0-9a-f]{64}", etag):
        raise SystemExit("server did not return X-Linked-Size / a 64-hex X-Linked-ETag; is this an LFS file URL?")
    return {**model, "size_bytes": int(size), "sha256": etag}


def main(argv):
    if len(argv) != 2:
        raise SystemExit(__doc__)
    raw = json.loads(CATALOG.read_text())
    if argv[1] == "all":  # pin every auto-eligible entry; ones whose URL does not exist are reported and skipped
        for i, m in enumerate(raw["models"]):
            if not m.get("auto", True):
                continue
            try:
                raw["models"][i] = pin(m, headers_for(m["url"]))
                print("pinned", m["id"])
            except SystemExit as e:
                print("SKIPPED", m["id"], "-", e)
        CATALOG.write_text(json.dumps(raw, indent=2) + "\n")
        return 0
    for i, m in enumerate(raw["models"]):
        if m["id"] == argv[1]:
            raw["models"][i] = pin(m, headers_for(m["url"]))
            CATALOG.write_text(json.dumps(raw, indent=2) + "\n")
            print(f"pinned {m['id']}: {raw['models'][i]['size_bytes']} bytes, sha256 {raw['models'][i]['sha256']}")
            return 0
    raise SystemExit(f"no model {argv[1]!r} in {CATALOG}")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
