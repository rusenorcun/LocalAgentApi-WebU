"""Strata entegrasyonu: GPU kapisi gecisleri (Strata <-> Ollama) ve Ollama/OpenAI donusumu."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from server import config
from server.services import model_gate as g
from server.services import strata

_REAL_ENSURE, _REAL_UNLOAD_ALL = strata.ensure_loaded, strata.unload_all


@pytest.fixture(autouse=True)
def gate(monkeypatch):
    g._reset_for_tests()
    monkeypatch.setattr(config, "STRATA_ENABLED", True)
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", True)
    ns = SimpleNamespace(events=[], up=set())

    async def fake_size(client, name):
        return 20e9 if name.startswith("big") else 1e9

    async def fake_evict(client, model, keep, all_models=False):
        ns.events.append(("evict", model, all_models))

    async def fake_ensure(model):
        ns.events.append(("start", model))
        ns.up = {model}

    async def fake_stop_all(except_=None):
        if ns.up:
            ns.events.append(("stop", sorted(ns.up)))
        ns.up = set()

    monkeypatch.setattr(g, "_model_size", fake_size)
    monkeypatch.setattr(g, "_evict_other_big", fake_evict)
    monkeypatch.setattr(strata, "ensure_loaded", fake_ensure)
    monkeypatch.setattr(strata, "unload_all", fake_stop_all)
    yield ns
    g._reset_for_tests()


def test_names():
    assert strata.is_strata("strata/qwen4")
    assert strata.is_strata("strata/qwen4:latest")       # model_gate._norm bicimi
    assert not strata.is_strata("qwen4:latest")
    assert strata.headers("strata/qwen4") == {"Host": "127.0.0.1:8082"}


async def test_strata_claim_unloads_all_ollama_then_starts(gate):
    async with g.claim("strata/qwen4"):
        pass
    assert gate.events == [("evict", "", True), ("start", "strata/qwen4:latest")]


async def test_ollama_big_model_stops_strata_first(gate):
    async with g.claim("strata/qwen4"):
        pass
    gate.events.clear()
    async with g.claim("big-a"):
        pass
    assert gate.events == [("stop", ["strata/qwen4:latest"]), ("evict", "big-a:latest", False)]


async def test_image_stops_strata(gate):
    gate.up = {"strata/qwen4"}
    async with g.image():
        pass
    assert gate.events[0] == ("stop", ["strata/qwen4"])


async def test_strata_waits_for_active_ollama_model(gate):
    order, ev = [], asyncio.Event()

    async def hold(model, name, wait=None):
        async with g.claim(model):
            order.append(f"start:{name}")
            if wait:
                await wait.wait()
            order.append(f"end:{name}")

    ta = asyncio.create_task(hold("big-a", "ollama", ev))
    await asyncio.sleep(0.05)
    ts = asyncio.create_task(hold("strata/qwen4", "strata"))
    await asyncio.sleep(0.05)
    assert order == ["start:ollama"]                  # Strata, Ollama bitene kadar bekler
    assert g.strata_busy()
    ev.set()
    await asyncio.gather(ta, ts)
    assert order == ["start:ollama", "end:ollama", "start:strata", "end:strata"]


async def test_strata_claimed_even_when_sequential_off(gate, monkeypatch):
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)
    async with g.internal("strata/qwen4"):
        assert g.stats()["active"][0]["model"] == "strata/qwen4:latest"
    assert ("start", "strata/qwen4:latest") in gate.events


async def test_start_failure_reaches_caller(gate, monkeypatch):
    async def boom(model):
        raise strata.StrataError("ajan yok")
    monkeypatch.setattr(strata, "ensure_loaded", boom)
    with pytest.raises(strata.StrataError):
        async with g.claim("strata/qwen4"):
            pass
    assert g.stats()["active"] == []


def test_message_conversion_tool_round_trip():
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hava?", "images": ["QUJD"]},
        {"role": "assistant", "content": "",
         "tool_calls": [{"function": {"name": "web_search", "arguments": {"query": "istanbul"}}}]},
        {"role": "tool", "content": "15C", "name": "web_search"},
    ]
    out = strata._to_openai_messages(msgs)
    assert out[1]["content"][1]["image_url"]["url"] == "data:image/png;base64,QUJD"
    tc = out[2]["tool_calls"][0]
    assert tc["type"] == "function" and json.loads(tc["function"]["arguments"]) == {"query": "istanbul"}
    assert out[3] == {"role": "tool", "tool_call_id": tc["id"], "content": "15C"}


def test_payload_options_and_thinking():
    req = strata.to_openai_payload({
        "model": "strata/qwen4", "messages": [], "think": False,
        "options": {"num_ctx": 8192, "temperature": 0.2, "num_predict": 100, "num_gpu": 99},
        "tools": [{"type": "function", "function": {"name": "x"}}],
    }, stream=True)
    assert req["chat_template_kwargs"] == {"enable_thinking": False}
    assert req["temperature"] == 0.2 and req["max_tokens"] == 100
    assert "num_ctx" not in req and req["stream_options"] == {"include_usage": True}
    assert req["tools"][0]["function"]["name"] == "x"


async def test_stream_conversion():
    def sse(obj):
        return f"data: {json.dumps(obj)}\n\n"

    body = "".join([
        sse({"choices": [{"delta": {"role": "assistant", "content": ""}}]}),
        sse({"choices": [{"delta": {"reasoning_content": "düşün"}}]}),
        sse({"choices": [{"delta": {"content": "Mer"}}]}),
        sse({"choices": [{"delta": {"content": "haba"}}]}),
        sse({"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1",
                                                     "function": {"name": "web_search", "arguments": "{\"qu"}}]}}]}),
        sse({"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "ery\": \"a\"}"}}]}}]}),
        sse({"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3},
             "timings": {"predicted_ms": 12.5}}),
        "data: [DONE]\n\n",
    ])
    seen = {}

    def handler(request: httpx.Request):
        seen["host"] = request.headers["host"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        chunks = [ch async for ch in strata.chat_stream(c, {"model": "strata/qwen4", "messages": [],
                                                              "think": True})]
    assert seen["host"] == "127.0.0.1:8082"
    assert seen["body"]["chat_template_kwargs"] == {"enable_thinking": True}
    assert chunks[0]["message"]["thinking"] == "düşün"
    assert "".join(c["message"].get("content", "") for c in chunks) == "Merhaba"
    last = chunks[-1]
    assert last["done"] and last["prompt_eval_count"] == 7 and last["eval_count"] == 3
    assert last["eval_duration"] == 12_500_000
    assert last["message"]["tool_calls"] == [
        {"id": "c1", "function": {"name": "web_search", "arguments": {"query": "a"}}}]


async def test_idle_watch_stops_only_when_unused(gate, monkeypatch):
    real_sleep = asyncio.sleep
    monkeypatch.setattr(config, "STRATA_IDLE_STOP_S", 100)
    monkeypatch.setattr(strata.asyncio, "sleep", lambda s: real_sleep(0))

    async def fake_running():
        return sorted(gate.up)
    monkeypatch.setattr(strata, "running", fake_running)
    gate.up = {"strata/qwen4"}
    clock = {"t": 1000.0}
    monkeypatch.setattr(strata.time, "monotonic", lambda: clock["t"])
    strata.touch()

    task = asyncio.create_task(strata._idle_loop())
    await real_sleep(0.01)
    assert gate.up == {"strata/qwen4"}               # henuz 100 sn dolmadi
    async with g.claim("strata/qwen4"):              # kullanimdayken asla durmaz
        clock["t"] += 500
        await real_sleep(0.01)
        assert gate.up                               # hala calisiyor
    clock["t"] += 101                                # birakildiktan 101 sn sonra
    await asyncio.wait_for(task, 1)
    assert gate.up == set()


# ── Bosalt/yukle yasam dongusu (sunucu acik kalir) ──────────────────────────

@pytest.fixture
def life(monkeypatch):
    """Gercek ensure_loaded/unload; Strata sunucusu ve ajan sahte."""
    # Testler iki modelle yazildi; config'e yeni Strata modeli eklenince bozulmasin.
    monkeypatch.setattr(config, "STRATA_MODELS", {k: config.STRATA_MODELS[k]
                                                  for k in ("strata/qwen4", "strata/qwen4-sansursuz")})
    ns = SimpleNamespace(st={"strata/qwen4": "down", "strata/qwen4-sansursuz": "down"}, calls=[])

    async def fake_state(model, timeout=2.0):
        return ns.st[strata._key(model)]

    async def fake_control(model, path, timeout):
        m = strata._key(model)
        ns.calls.append((path.split("?")[0], m))
        if path.startswith("/load"):
            ns.st[m] = "loaded"
            return httpx.Response(200, json={"status": "loaded"})
        ns.st[m] = "unloaded"
        return httpx.Response(200, json={"status": "unloaded"})

    async def fake_agent(method, path, *, timeout, **kw):
        prof = kw["json"]["profile"]
        m = next(k for k, v in config.STRATA_MODELS.items() if v["profile"] == prof)
        ns.calls.append((path, m))
        ns.st[m] = "loaded" if path == "/start" else "down"
        return {"ok": True}

    monkeypatch.setattr(strata, "state", fake_state)
    monkeypatch.setattr(strata, "_control", fake_control)
    monkeypatch.setattr(strata, "_agent", fake_agent)
    monkeypatch.setattr(strata, "_start_watchdog", lambda: None)
    monkeypatch.setattr(strata, "ensure_loaded", _REAL_ENSURE)
    monkeypatch.setattr(strata, "unload_all", _REAL_UNLOAD_ALL)
    return ns


async def test_server_down_is_started_via_agent(life):
    await strata.ensure_loaded("strata/qwen4")
    assert life.calls == [("/start", "strata/qwen4")]


async def test_open_server_only_loads_model(life):
    life.st["strata/qwen4"] = "unloaded"
    await strata.ensure_loaded("strata/qwen4")
    assert life.calls == [("/load", "strata/qwen4")]        # ajan/baslatma yok


async def test_already_loaded_does_nothing(life):
    life.st["strata/qwen4"] = "loaded"
    await strata.ensure_loaded("strata/qwen4")
    assert life.calls == []


async def test_switching_strata_models_unloads_the_other(life):
    life.st.update({"strata/qwen4": "loaded", "strata/qwen4-sansursuz": "unloaded"})
    await strata.ensure_loaded("strata/qwen4-sansursuz")
    assert life.calls == [("/unload", "strata/qwen4"), ("/load", "strata/qwen4-sansursuz")]
    assert life.st == {"strata/qwen4": "unloaded", "strata/qwen4-sansursuz": "loaded"}


async def test_unload_all_keeps_servers_open(life):
    life.st.update({"strata/qwen4": "loaded", "strata/qwen4-sansursuz": "unloaded"})
    await strata.unload_all()
    assert life.calls == [("/unload", "strata/qwen4")]
    assert life.st["strata/qwen4"] == "unloaded"             # "down" degil: sunucu acik


async def test_state_parsing(monkeypatch):
    bodies = {}

    def handler(request):
        return httpx.Response(200, json=bodies["b"])

    real = httpx.AsyncClient
    monkeypatch.setattr(strata.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler)))
    bodies["b"] = {"data": [{"id": "q", "status": {"value": "loaded"}}]}
    assert await strata.state("strata/qwen4") == "loaded"
    bodies["b"] = {"data": [{"id": "q", "status": {"value": "unloaded"}}]}
    assert await strata.state("strata/qwen4") == "unloaded"
    bodies["b"] = {"data": []}
    assert await strata.state("strata/qwen4") == "unloaded"


async def test_ensure_catalog_drops_removed_strata_models():
    """config'ten cikarilan "strata/" modeli katalogdan silinir; Ollama satirlarina dokunulmaz."""
    from sqlalchemy import select
    from server import database as db
    async with db.async_session_maker() as s:
        for n in ("strata/eski-model", "gemma4:12b"):
            s.add(db.ModelCatalog(ollama_name=n, name_i18n_json="{}", desc_i18n_json="{}",
                                  strengths_json="[]"))
        await s.commit()
    await db._ensure_strata_catalog()
    async with db.async_session_maker() as s:
        names = set((await s.execute(select(db.ModelCatalog.ollama_name))).scalars())
    assert "strata/eski-model" not in names and "gemma4:12b" in names
    assert set(config.STRATA_MODELS) <= names
