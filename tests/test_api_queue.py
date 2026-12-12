"""API (/v1/chat/completions, /v1/completions) GPU kapisi: farkli buyuk model sirayla, ayni model birlikte."""
import asyncio
import json
import secrets

import httpx
import pytest

from server import config, database
from server.database import ApiKey, User
from server.main import app
from server.routers import ollama_openai
from server.routers.api_keys import _hash_key
from server.services import model_gate

REAL = httpx.AsyncClient
CHAT = "/api/v2/openai/v1/chat/completions"
COMP = "/api/v2/openai/v1/completions"
LOCAL = {"id": "__local_default__", "name": "Yerel", "is_local": True, "is_default": True,
         "enabled": True, "base_url": "http://fake-ollama:11434"}
REMOTE = {"id": "uzak1", "name": "Uzak", "is_local": False, "is_default": True,
          "enabled": True, "base_url": "http://remote-ollama:11434"}


class FakeOllama:
    """Ollama taklidi: hold(model) ile yanit tutulur, release(model) ile birakilir."""

    def __init__(self):
        self.started, self.finished, self.gates = [], [], {}

    def hold(self, model):
        self.gates[model] = asyncio.Event()

    def release(self, model):
        self.gates[model].set()

    async def __call__(self, request: httpx.Request):
        body = json.loads(request.content)
        model = body["model"]
        self.started.append(model)
        ev = self.gates.get(model)
        if ev is not None:
            await ev.wait()
        self.finished.append(model)
        if request.url.path.endswith("/api/generate"):
            if body.get("stream"):
                lines = [{"response": "mer", "done": False}, {"response": "", "done": True}]
                return httpx.Response(200, content=("\n".join(json.dumps(x) for x in lines) + "\n").encode())
            return httpx.Response(200, json={"response": "merhaba", "done": True,
                                             "prompt_eval_count": 1, "eval_count": 1})
        if body.get("stream"):
            lines = [{"message": {"content": "merhaba"}, "done": False},
                     {"message": {"content": ""}, "done": True, "prompt_eval_count": 1, "eval_count": 1}]
            return httpx.Response(200, content=("\n".join(json.dumps(x) for x in lines) + "\n").encode())
        return httpx.Response(200, json={"message": {"content": "merhaba"},
                                         "prompt_eval_count": 1, "eval_count": 1})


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
    monkeypatch.setattr(ollama_openai, "_load_connections", lambda: [LOCAL])
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kw: REAL(transport=httpx.MockTransport(fake), **kw))
    raw = "loc_" + secrets.token_urlsafe(24)
    async with database.async_session_maker() as s:
        u = User(username="kuyruk", pass_hash="x", role="user")
        s.add(u)
        await s.flush()
        s.add(ApiKey(user_id=u.id, name="k", key_hash=_hash_key(raw), scopes=""))
        await s.commit()
    client = REAL(transport=httpx.ASGITransport(app=app), base_url="http://t",
                  headers={"Authorization": f"Bearer {raw}"})
    yield fake, client
    await client.aclose()
    model_gate._reset_for_tests()


async def wait_until(cond, timeout=3.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        if cond():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("beklenen durum olusmadi")


def chat(c, model, stream=False):
    return c.post(CHAT, json={"model": model, "messages": [{"role": "user", "content": "x"}],
                              "stream": stream})


async def test_second_big_model_waits_until_the_first_finishes(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(chat(c, "big-b"))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    await asyncio.sleep(0.1)
    assert fake.started == ["big-a"]                       # big-b henuz Ollama'ya ulasmadi
    fake.release("big-a")
    r1, r2 = await asyncio.gather(t1, t2)
    assert (r1.status_code, r2.status_code) == (200, 200)
    assert fake.started == ["big-a", "big-b"] and fake.finished[0] == "big-a"
    assert r2.json()["choices"][0]["message"]["content"] == "merhaba"
    assert model_gate.stats()["active"] == [] and model_gate.stats()["api_models"] == {}


async def test_same_big_model_requests_run_concurrently(env):
    fake, c = env
    fake.hold("big-a")
    tasks = [asyncio.create_task(chat(c, "big-a")) for _ in range(2)]
    await wait_until(lambda: fake.started == ["big-a", "big-a"])
    assert model_gate.stats()["waiting"] == []
    fake.release("big-a")
    assert [r.status_code for r in await asyncio.gather(*tasks)] == [200, 200]


async def test_small_model_passes_while_a_big_one_is_running(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    r = await asyncio.wait_for(chat(c, "small-x"), 3)
    assert r.status_code == 200
    fake.release("big-a")
    await t1


async def test_remote_connection_bypasses_the_gate(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(ollama_openai, "_load_connections", lambda: [REMOTE])
    fake.hold("big-a")
    fake.hold("big-b")
    t1 = asyncio.create_task(chat(c, "big-a"))
    t2 = asyncio.create_task(chat(c, "big-b"))
    await wait_until(lambda: sorted(fake.started) == ["big-a", "big-b"])    # ikisi de aninda Ollama'da
    assert model_gate.stats()["waiting"] == []
    fake.release("big-a")
    fake.release("big-b")
    assert [r.status_code for r in await asyncio.gather(t1, t2)] == [200, 200]


async def test_nonstream_queue_timeout_is_a_503_with_retry_after(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(config, "GATE_QUEUE_TIMEOUT_S", 0.2)
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    r = await chat(c, "big-b")
    assert r.status_code == 503 and r.headers["retry-after"] == "30"
    err = r.json()["error"]
    assert err["type"] == "queue_timeout" and "Sırada bekleme süresi doldu" in err["message"]
    assert fake.started == ["big-a"] and model_gate.stats()["waiting"] == []
    fake.release("big-a")
    assert (await t1).status_code == 200


async def test_stream_sends_keepalive_comments_while_waiting_then_the_answer(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(config, "GATE_KEEPALIVE_S", 0.05)
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(chat(c, "big-b", stream=True))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    await asyncio.sleep(0.3)
    fake.release("big-a")
    r2 = await t2
    await t1
    assert r2.status_code == 200 and r2.headers["content-type"].startswith("text/event-stream")
    assert r2.text.count(": sirada") >= 2
    assert "merhaba" in r2.text and r2.text.rstrip().endswith("data: [DONE]")
    assert r2.text.index(": sirada") < r2.text.index("merhaba")


async def test_stream_queue_timeout_emits_an_error_event_and_done(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(config, "GATE_QUEUE_TIMEOUT_S", 0.2)
    monkeypatch.setattr(config, "GATE_KEEPALIVE_S", 0.05)
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    r = await chat(c, "big-b", stream=True)
    assert r.status_code == 200
    assert "queue_timeout" in r.text and r.text.rstrip().endswith("data: [DONE]")
    assert "merhaba" not in r.text and fake.started == ["big-a"]
    assert model_gate.stats()["waiting"] == []
    fake.release("big-a")
    await t1


async def test_client_that_gives_up_while_waiting_frees_its_place(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(chat(c, "big-b"))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    t2.cancel()
    await asyncio.gather(t2, return_exceptions=True)
    await wait_until(lambda: model_gate.stats()["waiting"] == [])
    fake.release("big-a")
    await t1
    r = await asyncio.wait_for(chat(c, "big-c"), 3)               # kapi tikanmadi
    assert r.status_code == 200 and "big-b" not in fake.started


async def test_stream_client_disconnect_while_waiting_frees_its_place(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(config, "GATE_KEEPALIVE_S", 0.05)
    fake.hold("big-a")
    t1 = asyncio.create_task(chat(c, "big-a"))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(chat(c, "big-b", stream=True))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    t2.cancel()
    await asyncio.gather(t2, return_exceptions=True)
    await wait_until(lambda: model_gate.stats()["waiting"] == [])
    fake.release("big-a")
    await t1
    assert model_gate.stats()["active"] == [] and model_gate.stats()["api_models"] == {}


async def test_completions_endpoint_is_gated_too(env):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(c.post(COMP, json={"model": "big-a", "prompt": "x"}))
    await wait_until(lambda: fake.started == ["big-a"])
    t2 = asyncio.create_task(c.post(COMP, json={"model": "big-b", "prompt": "x"}))
    await wait_until(lambda: len(model_gate.stats()["waiting"]) == 1)
    assert fake.started == ["big-a"]
    fake.release("big-a")
    r1, r2 = await asyncio.gather(t1, t2)
    assert r1.json()["choices"][0]["text"] == "merhaba" and r2.status_code == 200
    assert fake.started == ["big-a", "big-b"]


async def test_completions_nonstream_timeout_and_stream_keepalive(env, monkeypatch):
    fake, c = env
    fake.hold("big-a")
    t1 = asyncio.create_task(c.post(COMP, json={"model": "big-a", "prompt": "x"}))
    await wait_until(lambda: fake.started == ["big-a"])
    monkeypatch.setattr(config, "GATE_QUEUE_TIMEOUT_S", 0.2)
    monkeypatch.setattr(config, "GATE_KEEPALIVE_S", 0.05)
    r = await c.post(COMP, json={"model": "big-b", "prompt": "x"})
    assert r.status_code == 503 and r.headers["retry-after"] == "30"
    rs = await c.post(COMP, json={"model": "big-b", "prompt": "x", "stream": True})
    assert "queue_timeout" in rs.text and rs.text.rstrip().endswith("data: [DONE]")
    fake.release("big-a")
    await t1


async def test_slot_is_released_after_a_stream_completes(env):
    fake, c = env
    r = await chat(c, "big-a", stream=True)
    assert r.status_code == 200 and "merhaba" in r.text
    assert model_gate.stats()["active"] == [] and model_gate.stats()["api_models"] == {}
    r = await asyncio.wait_for(chat(c, "big-b"), 3)
    assert r.status_code == 200


async def test_gate_off_switch_lets_everything_through(env, monkeypatch):
    fake, c = env
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)
    fake.hold("big-a")
    fake.hold("big-b")
    t1 = asyncio.create_task(chat(c, "big-a"))
    t2 = asyncio.create_task(chat(c, "big-b"))
    await wait_until(lambda: sorted(fake.started) == ["big-a", "big-b"])
    assert model_gate.stats()["api_models"] == {"big-a:latest": 1, "big-b:latest": 1}
    fake.release("big-a")
    fake.release("big-b")
    await asyncio.gather(t1, t2)
