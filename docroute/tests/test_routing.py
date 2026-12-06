import pytest

from docroute.backends import MockReplica
from docroute.fallback import NoCapacity
from docroute.picker import LeastQueuePicker, Picker, RoundRobinPicker
from docroute.prefix_index import PrefixIndex
from docroute.tokenizer import chunk_hashes, render_prompt
from docroute.types import ChatRequest, PodState, UpstreamError

from helpers import Clock, make_route, nosleep, run

LONG = " ".join(f"word{i}" for i in range(200))


def req(text=LONG, model="m"):
    return ChatRequest(model, [{"role": "system", "content": text}, {"role": "user", "content": "hi"}])


# ------------------------------------------------------------ hashing / index
def test_chunk_hashes_are_prefix_stable():
    a = render_prompt([{"role": "user", "content": LONG}])
    b = render_prompt([{"role": "user", "content": LONG}, {"role": "assistant", "content": "ok"}, {"role": "user", "content": "more"}])
    ha, hb = chunk_hashes(a), chunk_hashes(b)
    assert len(ha) >= 10
    assert hb[: len(ha) - 1] == ha[:-1]  # all full chunks of the shorter prompt lead the longer one


def test_chunk_hashes_chain_so_a_changed_start_breaks_everything_after():
    h1 = chunk_hashes(" ".join(f"w{i}" for i in range(64)))
    h2 = chunk_hashes("zzz " + " ".join(f"w{i}" for i in range(63)))
    assert h1[0] != h2[0] and h1[-1] != h2[-1]


def test_prefix_index_match_and_leaf_first_eviction():
    idx = PrefixIndex(capacity_chunks=5)
    hs = [f"h{i}" for i in range(8)]
    idx.record("a", hs)
    assert idx.match("a", hs) == 5  # tail trimmed, leading run survives
    assert idx.match("a", ["x"] + hs) == 0
    assert idx.match("nope", hs) == 0


def test_mock_replica_cache_trims_tail_first():
    async def go():
        r = MockReplica("p", cache_chunks=6)
        rq = req(" ".join(f"t{i}" for i in range(16 * 10)))
        first = await r.complete(rq)
        second = await r.complete(rq)
        return first, second

    first, second = run(go())
    assert first.cached_tokens == 0
    assert 0 < second.cached_tokens <= 6 * 16
    assert second.ttft_ms < first.ttft_ms


# ---------------------------------------------------------------- scoring
def pods(*specs):
    return [PodState(i, q, kv) for i, q, kv in specs]


def test_warm_replica_wins_when_load_is_similar():
    p = Picker()
    hs = chunk_hashes(req().prompt())
    p.index.record("a", hs)
    d = p.pick(hs, pods(("a", 1, 0.3), ("b", 1, 0.3)))
    assert d.pod_id == "a" and d.matched_chunks == len(hs)


def test_saturated_warm_replica_loses_to_idle_cold_one():
    p = Picker()
    hs = chunk_hashes(req().prompt())
    p.index.record("a", hs)
    d = p.pick(hs, pods(("a", 6, 0.95), ("b", 0, 0.10)))
    assert d.pod_id == "b"


def test_evaluate_is_pure_and_pick_records():
    p = Picker()
    hs = chunk_hashes(req().prompt())
    ps = pods(("a", 0, 0.0), ("b", 0, 0.0))
    p.evaluate(hs, ps)
    assert p.index.match("a", hs) == 0 and p.index.match("b", hs) == 0
    d = p.pick(hs, ps)
    assert p.index.match(d.pod_id, hs) == len(hs)


def test_fail_open_when_scoring_breaks():
    p = Picker()

    class Boom:
        name = "boom"

        def score(self, *_):
            raise RuntimeError("scorer exploded")

    p.scorers.append(Boom())
    d = p.pick(["h"], pods(("a", 3, 0.0), ("b", 1, 0.0)))
    assert d.fail_open and d.pod_id == "b"  # still routed, to the least-queued replica


def test_baselines():
    rr = RoundRobinPicker()
    ps = pods(("a", 0, 0.0), ("b", 0, 0.0), ("c", 0, 0.0))
    assert [rr.pick([], ps).pod_id for _ in range(4)] == ["a", "b", "c", "a"]
    assert LeastQueuePicker().pick([], pods(("a", 2, 0.0), ("b", 1, 0.0))).pod_id == "b"


# ---------------------------------------------------------------- fallback
def test_same_conversation_sticks_to_one_replica():
    route = make_route(local=3, cloud=0)

    async def go():
        msgs = [{"role": "system", "content": LONG}]
        seen = []
        for i in range(4):
            msgs.append({"role": "user", "content": f"question {i}"})
            d = await route.dispatch(ChatRequest("m", list(msgs)))
            seen.append(d.pod)
            msgs.append({"role": "assistant", "content": d.completion.content})
        return seen

    seen = run(go())
    assert len(set(seen)) == 1


def test_fallback_evicts_group_rewrites_model_and_recovers():
    clock = Clock()
    route = make_route(clock=clock)
    local = route.groups[0]
    for p in local.pods:
        p.ready = False

    async def go():
        a = await route.dispatch(req())
        b = await route.dispatch(req())
        for p in local.pods:
            p.ready = True
        c = await route.dispatch(req())  # still inside the 15 s window
        clock.advance(15.1)
        d = await route.dispatch(req())
        return a, b, c, d

    a, b, c, d = run(go())
    assert (a.group, a.attempts) == ("cloud", 2)  # the request that finds the outage is retried, not failed
    assert (b.group, b.attempts) == ("cloud", 1)  # local is skipped while evicted
    assert c.group == "cloud"
    assert d.group == "local"  # window over, local has priority again


def test_eviction_window_doubles_and_caps():
    clock = Clock()
    route = make_route(clock=clock, cloud=0)
    for p in route.groups[0].pods:
        p.ready = False

    async def fail_once():
        with pytest.raises(NoCapacity) as e:
            await route.dispatch(req())
        return e.value.retry_after_s

    assert run(fail_once()) == 15
    clock.advance(15.1)
    assert run(fail_once()) == 30
    for _ in range(6):
        clock.advance(200)
        last = run(fail_once())
    assert last == 120  # capped


def test_success_resets_failure_count():
    clock = Clock()
    route = make_route(clock=clock)
    g = route.groups[0]
    g.pods[0].ready = g.pods[1].ready = False
    run(route.dispatch(req()))
    assert g.failures == 1
    for p in g.pods:
        p.ready = True
    clock.advance(16)
    run(route.dispatch(req()))
    assert g.failures == 0


def test_non_retryable_upstream_error_is_not_retried():
    route = make_route()

    async def bad(self, r):
        raise UpstreamError(401, "upstream_http", "nope")

    route.groups[0].pods[0].complete = bad.__get__(route.groups[0].pods[0])
    route.groups[0].pods[1].complete = bad.__get__(route.groups[0].pods[1])
    with pytest.raises(UpstreamError) as e:
        run(route.dispatch(req()))
    assert e.value.status == 401
    assert not route.groups[0].is_evicted(route.clock())


def test_warm_loads_prefix_on_every_ready_replica():
    route = make_route(local=2, cloud=1)
    route.groups[0].pods[1].ready = False
    n = run(route.warm([{"role": "system", "content": LONG}, {"role": "user", "content": "warmup"}]))
    assert n == 2  # local-0 and cloud-0; the unready replica is skipped
    assert route.groups[0].pods[0].state().kv_util > 0
