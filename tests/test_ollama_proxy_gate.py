"""Ollama proxy (/api/v2/ollama/proxy/{id}/...) GPU kapisi: yerel baglanti sirali, uzak baglanti serbest."""
import asyncio
import json

import httpx
import pytest

from server import auth_v2, config
from server.database import User
from server.main import app
from server.routers import ollama_proxy
from server.services import model_gate

REAL = httpx.AsyncClient
LOCAL = {"id": "yerel", "is_local": True, "enabled": True, "api_key": "k-yerel",
         "base_url": "http://fake-ollama:11434"}
REMOTE = {"id": "uzak", "is_local": False, "enabled": True, "api_key": "k-uzak",
          "base_url": "http://remote-ollama:11434"}


def stream_json(payload: dict) -> httpx.Response:
    """Proxy yaniti aiter_raw() ile okur: hazir icerikli degil, akis tipi yanit gerekir."""
    return httpx.Response(200, headers={"content-type": "application/json"},
                          stream=httpx.ByteStream(json.dumps(payload).encode()))


class FakeOllama:
    def __init__(self):
        self.started, self.gates = [], {}

    def hold(self, model):
        self.gates[model] = asyncio.Event()

    def release(self, model):
        self.gates[model].set()

    async def __call__(self, request: httpx.Request):
        if request.method == "GET":
            return stream_json({"models": []})
        model = json.loads(request.content)["model"]
        self.started.append(model)
        ev = self.gates.get(model)
        if ev is not None:
            await ev.wait()
        return stream_json({"message": {"content": "merhaba"}, "done": True})


@pytest.fixture
async def env(monkeypatch):
    model_gate._reset_for_tests()
    fake = FakeOllama()

    async def fake_size(client, name):
        return 20e9 if name.startswith("big") else 1e9

    async def no_evict(client, model, keep):
        pass

    monkeypatch.setattr(model_gate, "_model_size", fake_size)
    monkeypatch.setattr(model_gate, "_evict_other_big", no_evict)
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", True)
    monkeypatch.setattr(ollama_proxy, "_load_connections", lambda: [LOCAL, REMOTE])
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kw: REAL(transport=httpx.MockTransport(fake), **kw))
    app.dependency_overrides[auth_v2.require_admin] = lambda: User(id=1, username="a", pass_hash="x", role="admin")
    client = REAL(transport=httpx.ASGITransport(app=app), base_url="http://t")
    yield fake, client
    await client.aclose()
    app.dependency_overrides.clear()
    model_gate._reset_for_tests()


def call(c, conn, model, path="api/chat"):
    key = {"yerel": "k-yerel", "uzak": "k-uzak"}[conn]
    return c.post(f"/api/v2/ollama/proxy/{conn}/{path}", headers={"Authorization": f"Bearer {key}"},
                  json={"model": model, "messages": []})


async def wait_until(cond, timeout=3.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        if cond():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("beklenen durum olusmadi")


async def test_local_connection_second_big_model_waits(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(call(c, "yerel", "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(call(c, "yerel", "big-b"))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    assert fake.started == ["big-a"]
    fake.release("big-a")
    r1, r2 = await asyncio.gather(t1, t2)
    assert (r1.status_code, r2.status_code) == (200, 200)
    assert fake.started == ["big-a", "big-b"]
    assert model_gate.stats()["active"] == [] and model_gate.stats()["api_models"] == {}


async def test_remote_connection_is_never_queued(env):
    fake, c = env
    fake.hold("big-a")
    fake.hold("big-b")
    t1 = asyncio.create_task(call(c, "uzak", "big-a"))
    t2 = asyncio.create_task(call(c, "uzak", "big-b"))
    await wait_until(lambda: sorted(fake.started) == ["big-a", "big-b"])
    assert model_gate.stats()["waiting"] == []
    fake.release("big-a")
    fake.release("big-b")
    assert [r.status_code for r in await asyncio.gather(t1, t2)] == [200, 200]


async def test_queue_timeout_is_a_503_before_anything_is_sent(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(config, "GATE_QUEUE_TIMEOUT_S", 0.2)
    fake.hold("big-a")
    t1 = asyncio.create_task(call(c, "yerel", "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    r = await call(c, "yerel", "big-b")
    assert r.status_code == 503 and r.headers["retry-after"] == "30"
    assert "Sırada bekleme süresi doldu" in r.json()["detail"]
    assert fake.started == ["big-a"] and model_gate.stats()["waiting"] == []
    fake.release("big-a")
    await t1


async def test_non_model_paths_do_not_touch_the_gate(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(call(c, "yerel", "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    r = await asyncio.wait_for(
        c.get("/api/v2/ollama/proxy/yerel/api/tags", headers={"Authorization": "Bearer k-yerel"}), 3)
    assert r.status_code == 200 and model_gate.stats()["waiting"] == []
    fake.release("big-a")
    await t1


async def test_client_that_gives_up_while_waiting_frees_its_place(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(call(c, "yerel", "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(call(c, "yerel", "big-b"))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    t2.cancel()
    await asyncio.gather(t2, return_exceptions=True)
    await wait_until(lambda: model_gate.stats()["waiting"] == [])
    fake.release("big-a")
    await t1
    r = await asyncio.wait_for(call(c, "yerel", "big-c"), 3)
    assert r.status_code == 200 and "big-b" not in fake.started


async def test_lease_is_released_when_the_upstream_fails(env, monkeypatch):
    fake, c = env

    async def boom(request):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kw: REAL(transport=httpx.MockTransport(boom), **kw))
    r = await call(c, "yerel", "big-a")
    assert r.status_code == 502
    assert model_gate.stats()["active"] == [] and model_gate.stats()["api_models"] == {}
