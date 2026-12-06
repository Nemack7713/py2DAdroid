from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .backends import MockReplica, OpenAICompatReplica
from .fallback import Group, ModelRoute
from .picker import POLICIES

class ConfigError(Exception):
    pass


def _find_placeholders(node, path="") -> list[str]:
    if isinstance(node, dict):
        return [p for k, v in node.items() for p in _find_placeholders(v, f"{path}.{k}")]
    if isinstance(node, list):
        return [p for i, v in enumerate(node) for p in _find_placeholders(v, f"{path}[{i}]")]
    return [f"{path} = {node}"] if isinstance(node, str) and "REPLACE_" in node else []


DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "backends.yaml"


@dataclass
class Config:
    models: dict = field(default_factory=dict)
    docs_model: str | None = None
    docs_dir: str = "docs-site"
    warm_docs: bool = True
    docs_max_tokens: int = 1024  # reasoning models spend tokens thinking before they answer
    api_keys: list = field(default_factory=list)


def load_config(path: str | os.PathLike | None = None) -> Config:
    p = Path(path or os.environ.get("DOCROUTE_CONFIG") or DEFAULT_CONFIG)
    return config_from_dict(yaml.safe_load(p.read_text()) or {}, base=p.parent.parent)


def config_from_dict(raw: dict, base: Path | None = None) -> Config:
    docs_dir = raw.get("docs_dir", "docs-site")
    if base and not Path(docs_dir).is_absolute():
        docs_dir = str(base / docs_dir)
    keys = [k.strip() for k in os.environ.get("DOCROUTE_API_KEYS", "").split(",") if k.strip()]
    return Config(
        models=raw.get("models", {}),
        docs_model=raw.get("docs_model"),
        docs_dir=docs_dir,
        warm_docs=raw.get("warm_docs", True),
        docs_max_tokens=int(raw.get("docs_max_tokens", 1024)),
        api_keys=keys or list(raw.get("api_keys", [])),
    )


def build_routes(cfg: Config, *, sleep_scale: float = 0.0, **route_kwargs) -> dict[str, ModelRoute]:
    left = _find_placeholders(cfg.models)
    if left:
        raise ConfigError("unfilled REPLACE_* placeholders in config: " + ", ".join(left))
    routes: dict[str, ModelRoute] = {}
    for name, m in cfg.models.items():
        groups = []
        for g in m["groups"]:
            gname = g["name"]
            if g.get("kind", "mock") == "mock":
                pods = [MockReplica(f"{gname}-{i}", sleep_scale=sleep_scale) for i in range(int(g.get("replicas", 1)))]
            else:
                pods = [
                    OpenAICompatReplica(f"{gname}-{i}", url, g.get("api_key_env"), extra_body=g.get("extra_body"))
                    for i, url in enumerate(g["endpoints"])
                ]
            policy = POLICIES[g.get("policy", "prefix_aware")]
            groups.append(Group(gname, pods, policy(), g.get("rewrite_model")))
        routes[name] = ModelRoute(name, groups, **route_kwargs)
    return routes
