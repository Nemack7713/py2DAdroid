"""Entry points the Android app calls through Chaquopy.

The app owns the lifecycle (foreground service, model download, llama-server process);
this module only turns the app's settings JSON into a gateway config and runs uvicorn
on a thread. All functions take/return JSON strings so the Kotlin side needs no
Python-object marshalling.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from .config import ConfigError, _find_placeholders, config_from_dict
from .gateway import GatewayState, build_app

_lock = threading.Lock()
_server = None
_thread: threading.Thread | None = None
_error: str | None = None


# Qwen3.5 thinks by default, which is slow on a phone. A third-party model card for a Qwen3.5-4B GGUF
# documents this per-request switch for llama-server; confirm it against your llama.cpp build.
LOCAL_EXTRA_BODY = {"chat_template_kwargs": {"enable_thinking": False}}


def build_config(s: dict) -> dict:
    """App settings -> gateway config dict.

    mode: "local" (llama-server on this phone), "lan" (llama-server on another machine)
          or "cloud" (OpenRouter only). OpenRouter is appended as fallback whenever a slug is set.
    """
    mode = s.get("mode", "local")
    served = s.get("served_as", "qwen3.5-4b")
    groups = []
    if mode == "local":
        groups.append({"name": "local", "kind": "openai", "policy": "prefix_aware",
                       "endpoints": [f"http://127.0.0.1:{int(s.get('llama_port', 8081))}/v1"],
                       "extra_body": s.get("extra_body", LOCAL_EXTRA_BODY)})
    elif mode == "lan":
        groups.append({"name": "lan", "kind": "openai", "policy": "prefix_aware",
                       "endpoints": [f"http://{s.get('lan_host', 'REPLACE_HOST')}:{int(s.get('llama_port', 8081))}/v1"],
                       "extra_body": s.get("extra_body", {})})
    elif mode != "cloud":
        raise ConfigError(f"unknown mode {mode!r}")
    if s.get("openrouter_slug") or mode == "cloud":
        groups.append({"name": "openrouter", "kind": "openai",
                       "endpoints": ["https://openrouter.ai/api/v1"],
                       "api_key_env": "OPENROUTER_API_KEY",
                       "rewrite_model": s.get("openrouter_slug") or "REPLACE_OPENROUTER_SLUG"})
    return {
        "docs_model": served, "docs_max_tokens": int(s.get("docs_max_tokens", 1024)),
        "docs_dir": s["docs_dir"], "warm_docs": False,
        "models": {served: {"groups": groups}},
    }


def start(settings_json: str) -> str:
    global _server, _thread, _error
    import uvicorn

    with _lock:
        if _thread and _thread.is_alive():
            return status()
        s = json.loads(settings_json)
        try:
            if s.get("openrouter_key"):
                os.environ["OPENROUTER_API_KEY"] = s["openrouter_key"]
            raw = build_config(s)
            left = _find_placeholders(raw["models"])
            if left:
                raise ConfigError("unfilled placeholders: " + ", ".join(left))
            cfg = config_from_dict(raw, base=Path(s["docs_dir"]).parent)
            app = build_app(GatewayState(cfg))
        except Exception as e:  # surface to the UI instead of crashing the service
            _error = f"{type(e).__name__}: {e}"
            return status()
        _error = None
        # Loopback only: other apps on the phone can reach it, the network cannot.
        conf = uvicorn.Config(app, host="127.0.0.1", port=int(s.get("port", 8080)), log_level="warning", lifespan="on")
        _server = uvicorn.Server(conf)
        _thread = threading.Thread(target=_server.run, name="docroute-gateway", daemon=True)
        _thread.start()
        return status()


def stop() -> str:
    global _server, _thread
    with _lock:
        if _server:
            _server.should_exit = True
        if _thread:
            _thread.join(timeout=5)
        alive = bool(_thread and _thread.is_alive())
        if not alive:
            _server = _thread = None
        return status()


def status() -> str:
    running = bool(_thread and _thread.is_alive() and _server and _server.started)
    return json.dumps({"running": running, "starting": bool(_thread and _thread.is_alive() and not running), "error": _error})


def export_note(metrics_text: str, base_url: str, api_key: str, vault_path: str, cert_pem: str, now: str) -> str:
    """Build the note and try REST. Returns JSON {ok, detail, fallback, markdown}."""
    from . import obsidian

    md = obsidian.build_note(metrics_text, now=now)
    r = obsidian.put_note(base_url, api_key, vault_path, md, cert_pem or None) if base_url else \
        obsidian.Result(False, "REST not configured", fallback=True)
    return json.dumps({"ok": r.ok, "detail": r.detail, "fallback": r.fallback, "markdown": md})
