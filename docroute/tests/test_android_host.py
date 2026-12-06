import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from docroute import android_host, obsidian
from docroute.config import ConfigError


def settings(**kw):
    s = {"docs_dir": "docs-site", "port": 0}
    s.update(kw)
    return s


def test_modes_build_expected_groups():
    local = android_host.build_config(settings(mode="local", openrouter_slug="x/y"))
    names = [g["name"] for g in local["models"]["qwen3.5-4b"]["groups"]]
    assert names == ["local", "openrouter"]
    assert local["models"]["qwen3.5-4b"]["groups"][0]["endpoints"] == ["http://127.0.0.1:8081/v1"]
    assert local["models"]["qwen3.5-4b"]["groups"][0]["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}
    cloud = android_host.build_config(settings(mode="cloud"))
    assert [g["name"] for g in cloud["models"]["qwen3.5-4b"]["groups"]] == ["openrouter"]
    with pytest.raises(ConfigError):
        android_host.build_config(settings(mode="bogus"))


def test_start_reports_placeholders_instead_of_crashing():
    out = json.loads(android_host.start(json.dumps(settings(mode="lan"))))  # lan_host unset -> REPLACE_HOST
    assert out["running"] is False and "REPLACE_HOST" in out["error"]


def test_gateway_starts_and_stops_on_a_thread(tmp_path, monkeypatch):
    import socket, time
    from pathlib import Path
    site = Path(__file__).resolve().parents[1] / "docs-site"
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
    out = json.loads(android_host.start(json.dumps(settings(mode="lan", lan_host="127.0.0.1", docs_dir=str(site), port=port))))
    assert out["error"] is None
    for _ in range(50):
        if json.loads(android_host.status())["running"]:
            break
        time.sleep(0.1)
    assert json.loads(android_host.status())["running"]
    assert urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=3).status == 200
    assert json.loads(android_host.stop())["running"] is False


class _Vault(BaseHTTPRequestHandler):
    seen = {}

    def do_PUT(self):
        n = int(self.headers["Content-Length"])
        _Vault.seen = {"path": self.path, "auth": self.headers.get("Authorization"), "body": self.rfile.read(n).decode()}
        self.send_response(204 if self.headers.get("Authorization") == "Bearer k" else 401)
        self.end_headers()

    def log_message(self, *a):
        pass


def test_obsidian_put_is_authenticated_and_falls_back_when_unreachable():
    srv = HTTPServer(("127.0.0.1", 0), _Vault)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    ok = obsidian.put_note(base, "k", "DocRoute/Session 1.md", "# hi")
    assert ok.ok and _Vault.seen["auth"] == "Bearer k" and _Vault.seen["path"] == "/vault/DocRoute/Session%201.md"
    bad = obsidian.put_note(base, "wrong", "a.md", "x")
    assert not bad.ok and not bad.fallback  # 401 is a config problem; falling back silently would hide it
    srv.shutdown()
    gone = obsidian.put_note(base, "k", "a.md", "x", timeout=1)
    assert not gone.ok and gone.fallback
    assert obsidian.put_note(base, "", "a.md", "x").fallback


def test_note_is_built_from_metrics():
    md = obsidian.build_note('# HELP x\nrequests_total{route="a"} 3\n', now="2026-12-05")
    assert "| `requests_total{route=\"a\"}` | 3 |" in md and "2026-12-05" in md
