"""Ana makine guc yonetimi: WoL uyandirma, bosta kapatma, ajan /power uclari."""
import asyncio
import importlib.util
import json
import time
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from server import config
from server.services import host_power as hp


@pytest.fixture(autouse=True)
def _wol(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "WOL_ENABLED", True)
    monkeypatch.setattr(config, "WOL_MAC", "D8:43:AE:61:05:20")
    monkeypatch.setattr(config, "WOL_RELAY_DIR", tmp_path / "wol")
    monkeypatch.setattr(config, "WOL_WAKE_TIMEOUT_S", 30.0)
    hp._reset_for_tests()
    yield
    hp._reset_for_tests()


class FakeHost:
    def __init__(self, up=True, wake_after=None):
        self.up = up
        self.wake_after = wake_after      # bu kadar send_wake'ten sonra uyanir
        self.wakes = 0
        self.agent_calls = []
        self.agent_status = {"state": "pending"}

    async def is_up(self, timeout=2.0):
        return self.up

    def send_wake(self):
        self.wakes += 1
        if self.wake_after is not None and self.wakes >= self.wake_after:
            self.up = True

    async def agent(self, method, path, **kw):
        self.agent_calls.append((method, path, kw.get("json")))
        if path == "/power/status":
            return self.agent_status
        return {"ok": True, "notify": False}


@pytest.fixture
def host(monkeypatch):
    h = FakeHost()
    monkeypatch.setattr(hp, "is_up", h.is_up)
    monkeypatch.setattr(hp, "send_wake", h.send_wake)
    monkeypatch.setattr(hp, "_agent", h.agent)

    async def fast_sleep(_s):
        return None
    monkeypatch.setattr(hp.asyncio, "sleep", fast_sleep)
    return h


def test_magic_packet():
    pkt = hp.magic_packet("D8-43-AE-61-05-20")
    assert pkt[:6] == b"\xff" * 6 and len(pkt) == 102
    assert pkt[6:12] == bytes.fromhex("D843AE610520")
    with pytest.raises(ValueError):
        hp.magic_packet("zz:zz")


def test_relay_request_file(tmp_path):
    hp._request_relay("D8:43:AE:61:05:20")
    data = json.loads((config.WOL_RELAY_DIR / "uyandir.json").read_text())
    assert data["mac"] == "D8:43:AE:61:05:20" and data["ts"] > 0


@pytest.mark.parametrize("method,path,want", [
    ("POST", "/api/v2/chats/abc/messages", True),
    ("POST", "/api/v2/chats/abc/regenerate", True),
    ("POST", "/api/v2/chats/abc/truncate", False),
    ("POST", "/api/v2/chats", False),
    ("GET", "/api/v2/chats/abc", False),
    ("GET", "/api/v2/openai/v1/models", True),
    ("POST", "/api/v2/openai/v1/chat/completions", True),
    ("OPTIONS", "/api/v2/openai/v1/chat/completions", False),
    ("POST", "/api/v2/ollama/proxy/local/api/chat", True),
    ("POST", "/api/v2/images/generate", True),
    ("GET", "/api/v2/images", False),
    ("POST", "/api/v2/auth/login", False),
    ("GET", "/api/v2/health", False),
])
def test_wants_host(method, path, want):
    assert hp.wants_host(method, path) is want


async def test_host_already_up_is_never_marked(host):
    await hp.ensure_awake()
    assert host.wakes == 0
    assert hp.stats()["woken_by_wol"] is False


async def test_wake_marks_woken_and_persists(host):
    host.up, host.wake_after = False, 2
    await hp.ensure_awake()
    assert host.wakes == 2
    assert hp.stats()["woken_by_wol"] is True
    saved = json.loads((config.WOL_RELAY_DIR / "durum.json").read_text())
    assert saved["woken_by_wol"] is True


async def test_wake_timeout(host, monkeypatch):
    host.up = False
    monkeypatch.setattr(config, "WOL_WAKE_TIMEOUT_S", 0.05)
    with pytest.raises(hp.HostAsleep):
        await hp.ensure_awake()
    assert hp.stats()["woken_by_wol"] is False


async def test_idle_shutdown_only_when_woken(host):
    hp._last_activity = time.time() - config.WOL_IDLE_SHUTDOWN_S - 1
    await hp.tick()                                   # makine zaten aciktı: dokunma
    assert host.agent_calls == []

    hp._set_woken(True)
    hp._last_activity = time.time() - config.WOL_IDLE_SHUTDOWN_S + 60
    await hp.tick()                                   # 30 dk dolmadi
    assert host.agent_calls == []

    hp._last_activity = time.time() - config.WOL_IDLE_SHUTDOWN_S - 1
    await hp.tick()
    assert host.agent_calls == [("POST", "/power/shutdown", {"delay_s": config.WOL_SHUTDOWN_DELAY_S})]
    assert hp.stats()["shutdown_pending"] is True


async def test_new_request_cancels_pending_shutdown(host):
    hp._set_woken(True)
    hp._last_activity = time.time() - config.WOL_IDLE_SHUTDOWN_S - 1
    await hp.tick()
    await hp.begin()
    hp.end()
    assert ("POST", "/power/cancel", {"reason": "yeni istek"}) in host.agent_calls
    assert hp.stats()["shutdown_pending"] is False
    assert hp.stats()["woken_by_wol"] is True          # hala WoL ile acik: sonra tekrar kapatilir


async def test_busy_postpones_shutdown(host, monkeypatch):
    hp._set_woken(True)
    hp._last_activity = time.time() - config.WOL_IDLE_SHUTDOWN_S - 1
    monkeypatch.setattr(hp, "busy", lambda: True)
    await hp.tick()
    assert host.agent_calls == []
    assert hp.stats()["idle_s"] < 5


async def test_user_cancel_clears_woken(host):
    hp._set_woken(True)
    hp._last_activity = time.time() - config.WOL_IDLE_SHUTDOWN_S - 1
    await hp.tick()
    host.agent_status = {"state": "cancelled", "reason": "user"}
    await hp.tick()
    assert hp.stats()["woken_by_wol"] is False
    assert hp.stats()["shutdown_pending"] is False


async def test_host_went_down_clears_state(host, monkeypatch):
    hp._set_woken(True)
    hp._last_activity = time.time() - config.WOL_IDLE_SHUTDOWN_S - 1
    await hp.tick()

    async def gone(method, path, **kw):
        return None
    monkeypatch.setattr(hp, "_agent", gone)
    host.up = False
    await hp.tick()
    assert hp.stats()["woken_by_wol"] is False


async def test_middleware_wakes_and_returns_503_when_asleep(host, monkeypatch):
    from fastapi import FastAPI
    app = FastAPI()

    @app.post("/api/v2/openai/v1/chat/completions")
    async def chat():
        return {"inflight": hp.stats()["inflight"]}

    @app.get("/api/v2/chats")
    async def chats():
        return {"ok": True}

    app.add_middleware(hp.HostPowerMiddleware)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/api/v2/openai/v1/chat/completions")
        assert r.status_code == 200 and r.json()["inflight"] == 1
        assert hp.stats()["inflight"] == 0

        host.up = False
        monkeypatch.setattr(config, "WOL_WAKE_TIMEOUT_S", 0.01)
        hp._up_until = 0.0
        r = await c.post("/api/v2/openai/v1/chat/completions")
        assert r.status_code == 503 and "uyanmadı" in r.json()["detail"]
        assert hp.stats()["inflight"] == 0
        r = await c.get("/api/v2/chats")               # LLM istegi degil: uyandirma yok
        assert r.status_code == 200


# ── Ana makinedeki ajan (scripts/strata_agent.py) ─────────────────────────────

def _load_agent():
    path = Path(__file__).resolve().parent.parent / "scripts" / "strata_agent.py"
    spec = importlib.util.spec_from_file_location("strata_agent_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_agent_silent_shutdown_when_unused(monkeypatch):
    ag = _load_agent()
    calls = []
    monkeypatch.setattr(ag, "_do_shutdown", lambda force: calls.append(force))
    monkeypatch.setattr(ag, "_log", lambda m: None)
    res = ag.power_shutdown(0)
    assert res["ok"] and res["notify"] is False
    deadline = time.time() + 3
    while not calls and time.time() < deadline:
        time.sleep(0.05)
    assert calls == [True]                             # kimse yok: zorla, bildirimsiz


def test_agent_notifies_and_user_can_cancel(monkeypatch):
    ag = _load_agent()
    calls = []
    monkeypatch.setattr(ag, "_do_shutdown", lambda force: calls.append(force))
    monkeypatch.setattr(ag, "_log", lambda m: None)
    st = ag.power_session({"idle_s": 5, "locked": False, "user": "u"})
    assert st["in_use"] is True
    res = ag.power_shutdown(180)
    assert res["notify"] is True
    assert ag.power_status()["state"] == "pending" and ag.power_status()["remaining_s"] > 170
    assert ag.power_cancel("user")["ok"]
    st = ag.power_status()
    assert st["state"] == "cancelled" and st["reason"] == "user"
    time.sleep(1.2)
    assert calls == []
    assert ag.power_cancel("user")["ok"] is False      # bekleyen yok


def test_agent_locked_session_is_not_in_use(monkeypatch):
    ag = _load_agent()
    ag.power_session({"idle_s": 1, "locked": True})
    assert ag.power_status()["in_use"] is False
    ag.power_session({"idle_s": 3600, "locked": False})
    assert ag.power_status()["in_use"] is False
