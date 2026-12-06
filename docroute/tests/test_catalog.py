import json
from pathlib import Path

from docroute.catalog import Model, load_catalog, plan

V = json.loads((Path(__file__).resolve().parents[1] / "catalog" / "plan_vectors.json").read_text())


def mk(**kw):
    base = dict(id="t", display="t", served_as="t", filename="m.gguf", **V["model"])
    base.update(kw)
    return Model(**base)


def test_shared_vectors():
    for c in V["cases"]:
        got = plan(mk(), ram_gb=c["ram_gb"], free_bytes=c["free_bytes"], partial_bytes=c["partial_bytes"])
        assert got == c["verdict"], c["name"]


def test_unpinned_refuses_even_with_resources():
    u = V["unpinned"]
    m = mk(url=u["url"], sha256=u["sha256"])
    assert plan(m, ram_gb=64, free_bytes=10**12) == u["verdict"]


def test_shipped_catalog_is_unpinned_until_filled_in():
    models = load_catalog()
    assert models and all(not m.pinned for m in models)  # we have not verified a real GGUF; the app must refuse


def test_default_model_is_the_phone_sized_one_and_pin_helper_fills_size_and_sha():
    import importlib.util, sys
    spec = importlib.util.spec_from_file_location("pin_model", Path(__file__).resolve().parents[1] / "scripts" / "pin_model.py")
    pm = importlib.util.module_from_spec(spec); spec.loader.exec_module(pm)
    first = load_catalog()[0]
    assert first.id == "qwen3.5-9b-q4km" and first.needs_ram_gb < 12  # phone-sized, best first
    assert plan(first, ram_gb=12, free_bytes=10**11) == "unpinned"      # until pin_model.py runs
    sha = "ab" * 32
    pinned = pm.pin({"id": "x"}, {"x-linked-size": "2740000000", "x-linked-etag": f'"{sha}"'})
    assert pinned["size_bytes"] == 2740000000 and pinned["sha256"] == sha
    try:
        pm.pin({"id": "x"}, {"x-linked-size": "1", "x-linked-etag": "not-a-sha"})
        assert False
    except SystemExit:
        pass


def test_best_fit_shared_vectors_and_rejection():
    from docroute.catalog import best_fit
    bf = V["best_fit"]
    models = [Model(id=m["id"], display=m["id"], served_as=m["id"], filename="f.gguf", params_b=m["params_b"],
                    bits_per_weight=m["bits_per_weight"], url=m["url"], size_bytes=m["size_bytes"], sha256=m["sha256"], auto=m["auto"])
              for m in bf["models"]]
    for c in bf["cases"]:
        got, verdict = best_fit(models, ram_gb=c["ram_gb"], free_bytes=c["free_bytes"])
        assert (got.id, verdict) == (c["id"], c["verdict"]), c["name"]


def test_shipped_catalog_is_ordered_best_to_smallest_and_35b_is_never_auto():
    ms = load_catalog()
    auto = [m for m in ms if m.auto]
    assert [m.weights_gb for m in auto] == sorted((m.weights_gb for m in auto), reverse=True)
    assert all(not m.auto for m in ms if m.params_b > 20)


def test_choosing_a_model_does_not_require_it_to_be_pinned():
    from docroute.catalog import best_fit, fits
    ms = load_catalog()
    assert all(not m.pinned for m in ms)                       # nothing pinned yet in the shipped catalog
    got, verdict = best_fit(ms, ram_gb=11.2, free_bytes=50 * 10**9)
    assert (got.id, verdict) == ("qwen3.5-9b-q4km", "ok")      # picked anyway; the app pins it at download time
    assert fits(ms[0], ram_gb=3, free_bytes=50 * 10**9) == "too_little_ram"
