"""Model-benzesimli GPU kapisi: FIFO sirasi, ayni modelin birlikte calismasi, zaman asimi, iptal."""
import asyncio
from types import SimpleNamespace

import pytest

from server import config
from server.services import model_gate as g


@pytest.fixture(autouse=True)
def gate(monkeypatch):
    g._reset_for_tests()
    ns = SimpleNamespace(evicts=[])

    async def fake_size(client, name):
        return 20e9 if name.startswith("big") else 1e9

    async def fake_evict(client, model, keep):
        ns.evicts.append((model, keep))

    monkeypatch.setattr(g, "_model_size", fake_size)
    monkeypatch.setattr(g, "_evict_other_big", fake_evict)
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", True)
    yield ns
    g._reset_for_tests()


async def hold(model, order, name, ev, **kw):
    async with g.claim(model, **kw):
        order.append(f"start:{name}")
        await ev.wait()
        order.append(f"end:{name}")


async def settle():
    await asyncio.sleep(0.05)


async def test_same_big_model_runs_concurrently():
    order, ev = [], asyncio.Event()
    tasks = [asyncio.create_task(hold("big-a", order, n, ev)) for n in ("1", "2", "3")]
    await settle()
    assert order == ["start:1", "start:2", "start:3"]
    assert [c["model"] for c in g.stats()["active"]] == ["big-a:latest"] * 3
    ev.set()
    await asyncio.gather(*tasks)
    assert g.stats()["active"] == [] and g.stats()["busy"] is False


async def test_different_big_model_waits_in_fifo_order():
    order = []
    ea, eb, ec = asyncio.Event(), asyncio.Event(), asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ea))
    await settle()
    tb = asyncio.create_task(hold("big-b", order, "b", eb))
    await settle()
    tc = asyncio.create_task(hold("big-c", order, "c", ec))
    await settle()
    assert order == ["start:a"]
    assert [w["model"] for w in g.stats()["waiting"]] == ["big-b:latest", "big-c:latest"]
    ea.set()
    await settle()
    assert order == ["start:a", "end:a", "start:b"]
    eb.set()
    await settle()
    ec.set()
    await asyncio.gather(ta, tb, tc)
    assert order == ["start:a", "end:a", "start:b", "end:b", "start:c", "end:c"]


async def test_no_starvation_new_same_model_request_queues_behind_the_waiter():
    order = []
    ea, eb, ea2 = asyncio.Event(), asyncio.Event(), asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ea))
    await settle()
    tb = asyncio.create_task(hold("big-b", order, "b", eb))
    await settle()
    ta2 = asyncio.create_task(hold("big-a", order, "a2", ea2))      # b'nin ARKASINA girmeli
    await settle()
    assert order == ["start:a"]
    ea.set()
    await settle()
    assert order == ["start:a", "end:a", "start:b"]                  # a2 hala bekliyor
    eb.set()
    await settle()
    assert order[-1] == "start:a2"
    ea2.set()
    await asyncio.gather(ta, tb, ta2)


async def test_consecutive_same_model_waiters_start_together_after_release():
    order = []
    ea, eb = asyncio.Event(), asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ea))
    await settle()
    tb1 = asyncio.create_task(hold("big-b", order, "b1", eb))
    tb2 = asyncio.create_task(hold("big-b", order, "b2", eb))
    await settle()
    ea.set()
    await settle()
    assert order[-2:] == ["start:b1", "start:b2"] or order[-2:] == ["start:b2", "start:b1"]
    eb.set()
    await asyncio.gather(ta, tb1, tb2)


async def test_image_is_exclusive_both_ways():
    order = []
    ea, ei = asyncio.Event(), asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ea))
    await settle()
    ti = asyncio.create_task(hold("", order, "img", ei, kind="image"))
    await settle()
    assert order == ["start:a"]                                      # gorsel model bitmeden baslamaz
    ea.set()
    await settle()
    assert order == ["start:a", "end:a", "start:img"]
    ea2 = asyncio.Event()
    ta2 = asyncio.create_task(hold("big-a", order, "a2", ea2))
    await settle()
    assert order[-1] == "start:img"                                  # model gorsel bitmeden baslamaz
    ei.set()
    await settle()
    assert order[-2:] == ["end:img", "start:a2"]
    ea2.set()
    await asyncio.gather(ta, ti, ta2)


async def test_small_models_remote_connections_and_empty_names_bypass_the_gate():
    order, ev = [], asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ev))
    await settle()
    async with g.claim("small-x"):                                    # kucuk model: aninda
        async with g.claim("big-b", local=False):                     # uzak baglanti: aninda
            async with g.claim(None):                                 # model adi yok: aninda
                assert [c["model"] for c in g.stats()["active"]] == ["big-a:latest"]
    assert g.stats()["waiting"] == []
    ev.set()
    await ta


async def test_unknown_size_counts_as_big(monkeypatch):
    async def no_size(client, name):
        return None

    monkeypatch.setattr(g, "_model_size", no_size)
    async with g.claim("mystery"):
        assert [c["model"] for c in g.stats()["active"]] == ["mystery:latest"]


async def test_gate_disabled_model_claims_bypass_but_image_still_applies(monkeypatch):
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)
    order, ev = [], asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ev))
    tb = asyncio.create_task(hold("big-b", order, "b", ev))
    await settle()
    assert order == ["start:a", "start:b"] and g.stats()["active"] == []
    ev.set()
    await asyncio.gather(ta, tb)
    async with g.claim("", kind="image"):
        assert g.stats()["active"][0]["kind"] == "image"


async def test_cancelled_waiter_leaves_the_queue_and_next_one_proceeds():
    order = []
    ea, ec = asyncio.Event(), asyncio.Event()
    ta = asyncio.create_task(hold("big-a", order, "a", ea))
    await settle()
    tb = asyncio.create_task(hold("big-b", order, "b", asyncio.Event()))
    await settle()
    tc = asyncio.create_task(hold("big-c", order, "c", ec))
    await settle()
    tb.cancel()
    await asyncio.gather(tb, return_exceptions=True)
    assert [w["model"] for w in g.stats()["waiting"]] == ["big-c:latest"]
    ea.set()
    await settle()
    assert order == ["start:a", "end:a", "start:c"]
    ec.set()
    await asyncio.gather(ta, tc)


async def test_timeout_raises_gate_timeout_and_cleans_the_queue():
    ev = asyncio.Event()
    ta = asyncio.create_task(hold("big-a", [], "a", ev))
    await settle()
    with pytest.raises(g.GateTimeout):
        await g.acquire("big-b", timeout=0.05)
    assert g.stats()["waiting"] == []
    ev.set()
    await ta
    async with g.claim("big-b"):                                      # kapi tikanmadi
        pass


async def test_timeout_none_waits_without_limit():
    ev = asyncio.Event()
    ta = asyncio.create_task(hold("big-a", [], "a", ev))
    await settle()
    tb = asyncio.create_task(g.acquire("big-b", timeout=None))
    await asyncio.sleep(0.15)
    assert not tb.done()
    ev.set()
    lease = await tb
    lease.release()
    await ta


async def test_body_exception_releases_the_claim():
    with pytest.raises(RuntimeError):
        async with g.claim("big-a"):
            raise RuntimeError("boom")
    assert g.stats()["active"] == [] and g.stats()["busy"] is False


async def test_release_is_idempotent():
    lease = await g.acquire("big-a", api=True)
    lease.release()
    lease.release()
    assert g.stats()["active"] == [] and g.stats()["api_models"] == {}


async def test_eviction_runs_once_per_period_with_keep(gate):
    ev = asyncio.Event()
    tasks = [asyncio.create_task(hold("big-a", [], str(i), ev, keep="orch")) for i in range(3)]
    await settle()
    assert gate.evicts == [("big-a:latest", "orch:latest")]
    ev.set()
    await asyncio.gather(*tasks)
    async with g.claim("big-a"):                                      # yeni donem: tekrar boşaltma
        pass
    assert len(gate.evicts) == 2


async def test_image_period_evicts_everything(gate):
    async with g.claim("", kind="image"):
        pass
    assert gate.evicts == [("", None)]


async def test_joiners_wait_for_the_leaders_eviction_to_finish(monkeypatch, gate):
    release_evict = asyncio.Event()

    async def slow_evict(client, model, keep):
        await release_evict.wait()

    monkeypatch.setattr(g, "_evict_other_big", slow_evict)
    order = []
    ev = asyncio.Event()
    t1 = asyncio.create_task(hold("big-a", order, "1", ev))
    await settle()
    t2 = asyncio.create_task(hold("big-a", order, "2", ev))
    await settle()
    assert order == []                                                # ikisi de bosaltma bitmesini bekler
    release_evict.set()
    await settle()
    assert sorted(order) == ["start:1", "start:2"]
    ev.set()
    await asyncio.gather(t1, t2)


async def test_leader_cancelled_during_eviction_releases_and_joiners_proceed(monkeypatch):
    started = asyncio.Event()
    calls = []

    async def hanging_evict(client, model, keep):
        calls.append(model)
        if len(calls) == 1:               # yalniz liderin bosaltmasi takilir
            started.set()
            await asyncio.Event().wait()

    monkeypatch.setattr(g, "_evict_other_big", hanging_evict)
    order = []
    ev = asyncio.Event()
    leader = asyncio.create_task(hold("big-a", order, "leader", ev))
    await started.wait()
    joiner = asyncio.create_task(hold("big-a", order, "joiner", ev))
    await settle()
    leader.cancel()
    await asyncio.gather(leader, return_exceptions=True)
    await settle()
    assert order == ["start:joiner"]                                  # lider iptal: joiner devam eder
    assert calls == ["big-a:latest", "big-a:latest"]                  # yarim kalan bosaltmayi joiner tamamlar
    assert len(g.stats()["active"]) == 1
    ev.set()
    await joiner
    assert g.stats()["active"] == []


async def test_cancel_right_after_grant_does_not_leak_the_claim():
    lease_a = await g.acquire("big-a")
    tb = asyncio.create_task(g.acquire("big-b"))
    await settle()
    assert [w["model"] for w in g.stats()["waiting"]] == ["big-b:latest"]
    lease_a.release()                 # b'ye verilir (future sonuclanir)...
    tb.cancel()                       # ...ama gorev calismadan iptal edilir
    await asyncio.gather(tb, return_exceptions=True)
    await settle()
    assert g.stats()["active"] == [] and g.stats()["waiting"] == []
    async with g.claim("big-c"):      # kapi tikanmadi
        pass


async def test_api_use_registers_api_models_and_times_out():
    async with g.api_use("big-a"):
        assert g.stats()["api_models"] == {"big-a:latest": 1}
        with pytest.raises(g.GateTimeout):
            async with g.api_use("big-b", timeout=0.05):
                pass
    assert g.stats()["api_models"] == {}


async def test_api_use_default_timeout_comes_from_config(monkeypatch):
    monkeypatch.setattr(config, "GATE_QUEUE_TIMEOUT_S", 0.05)
    async with g.api_use("big-a"):
        with pytest.raises(g.GateTimeout):
            async with g.api_use("big-b"):
                pass


async def test_api_remote_connection_is_counted_but_never_queued():
    async with g.api_use("big-a"):
        async with g.api_use("big-b", local=False):
            assert g.stats()["api_models"] == {"big-a:latest": 1, "big-b:latest": 1}
            assert g.stats()["waiting"] == []


async def test_internal_wraps_claim_and_passes_keep(gate):
    async with g.internal("big-a", keep="orch"):
        assert g.stats()["busy"] is True
    assert gate.evicts == [("big-a:latest", "orch:latest")]
    async with g.internal("small-x"):
        assert g.stats()["busy"] is False


async def test_internal_is_a_noop_when_gate_disabled(monkeypatch, gate):
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)
    async with g.internal("big-a"):
        assert g.stats()["busy"] is False
    assert gate.evicts == []


async def test_acquire_ticks_yields_none_while_waiting_then_the_lease():
    ev = asyncio.Event()
    ta = asyncio.create_task(hold("big-a", [], "a", ev))
    await settle()
    asyncio.get_running_loop().call_later(0.35, ev.set)
    items = [item async for item in g.acquire_ticks("big-b", timeout=5, tick=0.05)]
    assert items[-1] is not None and items[0] is None
    assert items.count(None) >= 2
    items[-1].release()
    await ta
    assert g.stats()["active"] == []


async def test_acquire_ticks_timeout_propagates():
    ev = asyncio.Event()
    ta = asyncio.create_task(hold("big-a", [], "a", ev))
    await settle()
    with pytest.raises(g.GateTimeout):
        async for _ in g.acquire_ticks("big-b", timeout=0.1, tick=0.03):
            pass
    assert g.stats()["waiting"] == []
    ev.set()
    await ta


async def test_closing_acquire_ticks_early_removes_the_waiter():
    ev = asyncio.Event()
    ta = asyncio.create_task(hold("big-a", [], "a", ev))
    await settle()
    gen = g.acquire_ticks("big-b", timeout=5, tick=0.03)
    assert await gen.__anext__() is None
    assert len(g.stats()["waiting"]) == 1
    await gen.aclose()
    assert g.stats()["waiting"] == []
    ev.set()
    await ta


async def test_acquire_ticks_lease_closed_before_delivery_is_released():
    gen = g.acquire_ticks("big-a", timeout=5, tick=0.5)
    lease = await gen.__anext__()                                     # bos kapi: aninda lease
    assert g.stats()["api_models"] == {"big-a:latest": 1}
    lease.release()
    await gen.aclose()
    assert g.stats()["active"] == [] and g.stats()["api_models"] == {}


async def test_stats_shape():
    ev = asyncio.Event()
    ta = asyncio.create_task(hold("big-a", [], "a", ev))
    await settle()
    tb = asyncio.create_task(hold("big-b", [], "b", ev))
    await settle()
    s = g.stats()
    assert s["busy"] is True and set(s) == {"busy", "api_models", "active", "waiting"}
    assert s["active"][0].keys() == {"kind", "model", "since_s"}
    assert s["waiting"][0].keys() == {"kind", "model", "waited_s"}
    ev.set()
    await asyncio.gather(ta, tb)
