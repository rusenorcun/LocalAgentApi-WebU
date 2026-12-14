"""Sohbet akisinda ana makine uyandirma: "uyandiriliyor" olayi, live_state, ara katman."""
import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from server import config
from server.services import host_power as hp
from server.services import live_state


@pytest.fixture(autouse=True)
def _wol(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "WOL_ENABLED", True)
    monkeypatch.setattr(config, "WOL_MAC", "D8:43:AE:61:05:20")
    monkeypatch.setattr(config, "WOL_RELAY_DIR", tmp_path / "wol")
    monkeypatch.setattr(config, "WOL_WAKE_TIMEOUT_S", 30.0)
    hp._reset_for_tests()
    yield
    hp._reset_for_tests()


class Host:
    def __init__(self, up):
        self.up = up
        self.wakes = 0
        self.checks = 0

    async def is_up(self, timeout=2.0):
        self.checks += 1
        return self.up

    def send_wake(self):
        self.wakes += 1
        self.up = True


@pytest.fixture
def host(monkeypatch):
    h = Host(up=True)
    monkeypatch.setattr(hp, "is_up", h.is_up)
    monkeypatch.setattr(hp, "send_wake", h.send_wake)
    real_sleep = asyncio.sleep

    async def fast_sleep(_s):
        await real_sleep(0)
    monkeypatch.setattr(hp.asyncio, "sleep", fast_sleep)
    return h


async def collect(model=None):
    evs = []

    async def emit(ev):
        evs.append(ev)
    woke = await hp.wake_for_stream(emit, model)
    return woke, evs


async def test_host_up_emits_nothing(host):
    woke, evs = await collect()
    assert woke is False and evs == []
    assert host.wakes == 0


async def test_wol_disabled_emits_nothing(host, monkeypatch):
    monkeypatch.setattr(config, "WOL_ENABLED", False)
    host.up = False
    woke, evs = await collect()
    assert woke is False and evs == [] and host.wakes == 0


async def test_host_down_emits_waking_then_ready(host):
    host.up = False
    woke, evs = await collect()
    assert woke is True
    assert [e["state"] for e in evs] == ["waking", "ready"]
    assert evs[0]["type"] == "wake" and "uyandırılıyor" in evs[0]["message"]
    assert host.wakes >= 1
    assert hp.stats()["woken_by_wol"] is True
    # Hemen ardindan gelen istek onbellekten "ayakta" gorur
    woke, evs = await collect()
    assert woke is False and evs == []


async def test_host_never_wakes_raises_after_waking_event(host, monkeypatch):
    host.up = False
    monkeypatch.setattr(hp, "send_wake", lambda: None)
    monkeypatch.setattr(config, "WOL_WAKE_TIMEOUT_S", 0.0)
    evs = []

    async def emit(ev):
        evs.append(ev)
    with pytest.raises(hp.HostAsleep):
        await hp.wake_for_stream(emit)
    assert [e["state"] for e in evs] == ["waking"]


async def test_strata_model_waits_for_agent(host, monkeypatch):
    host.up = False
    seen = {"n": 0}

    async def agent_up(timeout=2.0):
        seen["n"] += 1
        return seen["n"] >= 3

    monkeypatch.setattr(hp, "_agent_up", agent_up)
    from server.services import strata
    monkeypatch.setattr(strata, "is_strata", lambda m: (m or "").startswith("strata/"))
    woke, evs = await collect("strata/qwen")
    assert woke and seen["n"] == 3
    assert [e["state"] for e in evs] == ["waking", "ready"]


def test_wakes_in_stream_paths():
    assert hp.wakes_in_stream("POST", "/api/v2/chats/abc/messages")
    assert hp.wakes_in_stream("POST", "/api/v2/chats/abc/regenerate")
    assert not hp.wakes_in_stream("POST", "/api/v2/chats/abc/compact")
    assert not hp.wakes_in_stream("POST", "/api/v2/openai/v1/chat/completions")
    assert not hp.wakes_in_stream("GET", "/api/v2/chats/abc/messages")


async def test_middleware_does_not_block_chat_stream_but_counts_activity(host):
    """Sohbet akisi icin ara katman uyandirmayi beklemez (akis kendisi yapar)."""
    from fastapi import FastAPI
    app = FastAPI()
    host.up = False

    @app.post("/api/v2/chats/{cid}/messages")
    async def send(cid: str):
        return {"inflight": hp.stats()["inflight"], "up": host.up}

    @app.post("/api/v2/openai/v1/chat/completions")
    async def chat():
        return {"up": host.up}

    app.add_middleware(hp.HostPowerMiddleware)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/api/v2/chats/x/messages")
        assert r.status_code == 200
        assert r.json() == {"inflight": 1, "up": False}     # uyandirilmadan islendi
        assert host.wakes == 0 and hp.stats()["inflight"] == 0
        r = await c.post("/api/v2/openai/v1/chat/completions")
        assert r.json() == {"up": True} and host.wakes == 1  # /v1: eski davranis (once uyandir)


async def test_needs_wake_reports_ongoing_wake(host, monkeypatch):
    host.up = False
    gate = asyncio.Event()

    def slow_wake():
        host.wakes += 1

    monkeypatch.setattr(hp, "send_wake", slow_wake)
    real_sleep = asyncio.sleep

    async def sleep_until(_s):
        await gate.wait()
        await real_sleep(0)
    monkeypatch.setattr(hp.asyncio, "sleep", sleep_until)
    t = asyncio.create_task(hp.ensure_awake())
    await real_sleep(0.01)
    assert hp.waking() is True and hp.stats()["waking"] is True
    assert await hp.needs_wake() is True
    host.up = True
    gate.set()
    await t
    assert hp.waking() is False
    assert await hp.needs_wake() is False


def test_live_state_tracks_waking():
    cid = "wake-test"
    live_state.begin(cid)
    try:
        assert live_state.snapshot(cid)["waking"] is False
        live_state.push(cid, {"type": "wake", "state": "waking", "message": "..."})
        assert live_state.snapshot(cid)["waking"] is True
        live_state.push(cid, {"type": "wake", "state": "ready"})
        assert live_state.snapshot(cid)["waking"] is False
        live_state.push(cid, {"type": "wake", "state": "waking"})
        live_state.push(cid, {"type": "error", "message": "Ana makine uyanmadı"})
        snap = live_state.snapshot(cid)
        assert snap["waking"] is False and snap["error"]
    finally:
        live_state._STATES.pop(cid, None)


# ── Arka plan uretimi (POST /chats/{id}/messages) ────────────────────────────

async def _run_generation_events(monkeypatch, wake):
    from server.services import background_task as bt
    monkeypatch.setattr(hp, "wake_for_stream", wake)

    class Stop(Exception):
        pass

    def no_db():                                   # uyandirmadan sonra DB'ye gecildi
        raise Stop()
    monkeypatch.setattr(bt, "async_session_maker", no_db)
    q: asyncio.Queue = asyncio.Queue()
    await bt.run_generation(
        q, chat_id="wake-gen", user_msg_id=1, model_to_use="big-a", content="selam",
        user_persona=None, use_web=False, web_query="", images=None, gen_options={},
        is_first_turn=False, compaction_history={}, chat_snapshot={"messages": []})
    evs = []
    while not q.empty():
        evs.append(q.get_nowait())
    return evs


async def test_run_generation_emits_wake_events_before_generation(monkeypatch):
    calls = []

    async def wake(emit, model=None):
        calls.append(model)
        await emit({"type": "wake", "state": "waking", "message": hp.WAKE_MESSAGE})
        await emit({"type": "wake", "state": "ready"})
        return True

    evs = await _run_generation_events(monkeypatch, wake)
    types = [e and (e["type"], e.get("state")) for e in evs]
    assert types[:3] == [("start", None), ("wake", "waking"), ("wake", "ready")]
    assert calls == ["big-a"]
    assert evs[-1] is None
    live_state._STATES.pop("wake-gen", None)


async def test_run_generation_reports_host_asleep_as_error(monkeypatch):
    async def wake(emit, model=None):
        await emit({"type": "wake", "state": "waking", "message": hp.WAKE_MESSAGE})
        raise hp.HostAsleep("Ana makine 240 sn içinde uyanmadı.")

    evs = await _run_generation_events(monkeypatch, wake)
    assert [e and e["type"] for e in evs] == ["start", "wake", "error", None]
    assert "uyanmadı" in evs[2]["message"]
    snap = live_state.snapshot("wake-gen")
    assert snap["finished"] and snap["waking"] is False and "uyanmadı" in snap["error"]
    live_state._STATES.pop("wake-gen", None)
