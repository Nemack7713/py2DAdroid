"""Model catalog and the "can this phone take this model?" decision.

The Android app downloads the model *after* install, so it needs to decide, before
fetching tens of gigabytes, whether the download is allowed and likely to run.
The rules live here and in Kotlin (ModelPlan.kt); both are tested against
catalog/plan_vectors.json so they cannot drift apart silently.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().parents[2] / "catalog" / "models.json"

# Heuristics, not measurements. Weights are params * bits / 8; the runtime needs headroom
# for the KV cache, the compute buffers and Android itself. Adjust after measuring on a device.
OVERHEAD_FACTOR = 1.10
OVERHEAD_FIXED_GB = 4.0  # ~1.5 runtime/KV buffers + ~2.5 for Android itself and other apps
DISK_MARGIN = 1.05


@dataclass(frozen=True)
class Model:
    id: str
    display: str
    served_as: str
    params_b: float
    bits_per_weight: float
    url: str
    filename: str
    size_bytes: int
    sha256: str
    auto: bool = True  # False: never picked by best_fit (e.g. too big for any phone)

    @property
    def weights_gb(self) -> float:
        return self.params_b * self.bits_per_weight / 8

    @property
    def needs_ram_gb(self) -> float:
        return self.weights_gb * OVERHEAD_FACTOR + OVERHEAD_FIXED_GB

    @property
    def pinned(self) -> bool:
        return not any("REPLACE_" in s for s in (self.url, self.sha256, self.filename)) and self.size_bytes > 0


def load_catalog(path: str | Path | None = None) -> list[Model]:
    raw = json.loads(Path(path or CATALOG_PATH).read_text())
    if raw.get("schema") != 1:
        raise ValueError(f"unsupported catalog schema {raw.get('schema')!r}")
    return [Model(**{k: m[k] for k in Model.__dataclass_fields__ if k in m}) for m in raw["models"]]


def plan(model: Model, *, ram_gb: float, free_bytes: int, partial_bytes: int = 0) -> str:
    """Return 'unpinned' | 'too_little_ram' | 'no_space' | 'ok' (checked in that order)."""
    if not model.pinned:
        return "unpinned"
    if ram_gb < model.needs_ram_gb:
        return "too_little_ram"
    remaining = max(model.size_bytes - partial_bytes, 0)
    if free_bytes < remaining * DISK_MARGIN:
        return "no_space"
    return "ok"


def fits(model: Model, *, ram_gb: float, free_bytes: int, partial_bytes: int = 0) -> str:
    """Device check only ('too_little_ram' | 'no_space' | 'ok'); ignores whether the entry is pinned.

    The app pins size and checksum from Hugging Face at download time, so choosing a model must not
    depend on them. Unknown size falls back to the weights estimate.
    """
    if ram_gb < model.needs_ram_gb:
        return "too_little_ram"
    size = model.size_bytes or int(model.weights_gb * 1e9)
    if free_bytes < max(size - partial_bytes, 0) * DISK_MARGIN:
        return "no_space"
    return "ok"


def best_fit(models: list[Model], *, ram_gb: float, free_bytes: int, partial=lambda m: 0):
    """First auto-eligible model (list is ordered best -> smallest) whose plan is 'ok'.

    Returns (model, verdict). When nothing fits, returns the smallest eligible model with its
    verdict, so the UI can say why the phone is rejected instead of showing nothing.
    """
    cands = [m for m in models if m.auto]
    for m in cands:
        if fits(m, ram_gb=ram_gb, free_bytes=free_bytes, partial_bytes=partial(m)) == "ok":
            return m, "ok"
    last = cands[-1]
    return last, fits(last, ram_gb=ram_gb, free_bytes=free_bytes, partial_bytes=partial(last))
