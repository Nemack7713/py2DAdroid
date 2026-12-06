from pathlib import Path

import pytest

from docroute.config import ConfigError, build_routes, load_config

ANDROID = Path(__file__).resolve().parents[1] / "config" / "backends.android.yaml"


def test_android_config_refuses_to_start_with_placeholders():
    with pytest.raises(ConfigError) as e:
        build_routes(load_config(ANDROID))
    assert "REPLACE_HOST" in str(e.value) and "REPLACE_OPENROUTER_SLUG" in str(e.value)


def test_android_config_builds_once_filled_and_keeps_extra_body(tmp_path):
    text = ANDROID.read_text().replace("REPLACE_HOST", "192.168.1.50").replace("REPLACE_OPENROUTER_SLUG", "vendor/model")
    text = text.replace("extra_body: {}", "extra_body: {reasoning_effort: low}")
    p = tmp_path / "c.yaml"
    p.write_text(text)
    cfg = load_config(p)
    routes = build_routes(cfg)
    local, cloud = routes["qwen4-35b-a3b"].groups
    assert local.pods[0].base_url == "http://192.168.1.50:8081/v1"
    assert local.pods[0].extra_body == {"reasoning_effort": "low"}
    assert cloud.rewrite_model == "vendor/model"
    assert cfg.docs_max_tokens == 1024 and cfg.warm_docs is False


def test_default_config_uses_qwen4_and_has_no_placeholders():
    routes = build_routes(load_config())
    assert "qwen4-35b-a3b" in routes and "docs" in routes
