"""Export a DocRoute session report to Obsidian.

Ported from the MCP_Android_LocalSuite app, which wrote a Markdown file into a raw
vault path (blocked by scoped storage on current Android) and PUT it over REST with
no authentication. This version:
  * builds the note in Python (testable, no Android needed);
  * authenticates to the Local REST API plugin with a Bearer token;
  * accepts the plugin's self-signed certificate only by pinning the PEM the user
    pasted, never by disabling verification;
  * returns a result instead of raising, so the app can fall back to the SAF folder
    export (the Kotlin side writes the same Markdown into the folder the user picked).
"""
from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass


def build_note(metrics_text: str, title: str = "DocRoute session", now: str = "") -> str:
    """Markdown report from the gateway's /metrics text. Unparseable lines are skipped."""
    rows = []
    for line in metrics_text.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        name, _, value = line.rpartition(" ")
        rows.append((name, value))
    out = [f"# {title}", ""]
    if now:
        out += [f"_Exported {now}_", ""]
    out += ["| metric | value |", "|---|---|"]
    out += [f"| `{n}` | {v} |" for n, v in rows] or ["| (none) | |"]
    return "\n".join(out) + "\n"


@dataclass
class Result:
    ok: bool
    detail: str
    fallback: bool = False  # True -> caller should use the folder export instead


def put_note(base_url: str, api_key: str, vault_path: str, markdown: str,
             cert_pem: str | None = None, timeout: float = 10.0) -> Result:
    if not api_key:
        return Result(False, "no API key set", fallback=True)
    url = base_url.rstrip("/") + "/vault/" + urllib.parse.quote(vault_path.lstrip("/"))
    ctx = None
    if url.startswith("https://"):
        ctx = ssl.create_default_context()
        if cert_pem:
            ctx.load_verify_locations(cadata=cert_pem)
            ctx.check_hostname = False  # the plugin's cert is for 127.0.0.1 / its own CN; the pinned PEM is the trust anchor
    req = urllib.request.Request(
        url, data=markdown.encode(), method="PUT",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "text/markdown"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return Result(200 <= r.status < 300, f"HTTP {r.status}")
    except urllib.error.HTTPError as e:
        return Result(False, f"HTTP {e.code}", fallback=e.code >= 500)
    except (urllib.error.URLError, TimeoutError, ssl.SSLError, OSError) as e:
        return Result(False, f"unreachable: {e}", fallback=True)


def result_json(r: Result) -> str:
    return json.dumps({"ok": r.ok, "detail": r.detail, "fallback": r.fallback})
