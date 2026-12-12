"""Model basina API baglami (config.API_MODEL_NUM_CTX): oncelik, adlandirma, sohbet ucu ve Ollama proxy."""
import json
import secrets

import httpx
import pytest

from server import auth_v2, config, database
from server.database import ApiKey, ModelCatalog, User
from server.main import app
from server.routers import ollama_connections, ollama_openai, ollama_proxy
from server.routers.api_keys import _hash_key
from server.services import model_gate

REAL = httpx.AsyncClient
CHAT = "/api/v2/openai/v1/chat/completions"

AGREED = {
    "gpt-oss:20b": 131072,
    "gemma4:26b": 262144,          # azami
    "qwen4:latest": 131072,        # azami 1048576: buyuk baglamda KV CPU'ya tasar
    "qwen4-512k:latest": 524288,   # Modelfile num_ctx'i
}


# --- varsayilanlar ve ayristirma -----------------------------------------------------

def test_defaults_are_the_agreed_values():
    assert config.API_MODEL_NUM_CTX == AGREED
    assert config._DEFAULT_API_MODEL_NUM_CTX == AGREED


def test_parse_merges_env_over_defaults():
    p = config._parse_model_ctx('{"gemma4:26b": 65536, "yeni:1b": 4096}', AGREED)
    assert p["gemma4:26b"] == 65536 and p["yeni:1b"] == 4096
    assert p["gpt-oss:20b"] == 131072 and len(p) == len(AGREED) + 1


def test_parse_zero_removes_an_entry_and_never_mutates_defaults():
    p = config._parse_model_ctx('{"qwen4:latest": 0}', AGREED)
    assert "qwen4:latest" not in p and "gemma4:26b" in p
    assert AGREED["qwen4:latest"] == 131072


@pytest.mark.parametrize("raw", [None, "", "   ", "{bozuk", "[1, 2]", "5", '"x"', "null"])
def test_parse_invalid_input_falls_back_to_a_copy_of_the_defaults(raw):
    p = config._parse_model_ctx(raw, AGREED)
    assert p == AGREED and p is not AGREED


def test_parse_ignores_bad_values():
    p = config._parse_model_ctx('{"a:1": "abc", "b:1": 1.5, "c:1": true, "d:1": -5, "e:1": 2048, "f:1": null}', AGREED)
    assert {k for k in p} - set(AGREED) == {"e:1"} and p["e:1"] == 2048


# --- model adi eslesmesi -----------------------------------------------------------------

def test_model_num_ctx_lookup_and_name_normalization(monkeypatch):
    monkeypatch.setattr(config, "API_MODEL_NUM_CTX",
                        {"gemma4:26b": 262144, "qwen3.8:latest": 131072, "Org/Model:7b": 8192, "etiketsiz": 4096})
    f = ollama_connections.model_num_ctx
    assert f("gemma4:26b") == 262144 and f("  gemma4:26b ") == 262144
    assert f("qwen3.8") == 131072 and f("qwen3.8:latest") == 131072     # etiketsiz = :latest
    assert f("etiketsiz") == 4096 and f("etiketsiz:latest") == 4096     # sozlukte etiketsiz yazilsa da
    assert f("Org/Model:7b") == 8192
    assert f("gemma4") == 0 and f("gemma4:12b") == 0                    # baska etiket = baska model
    assert f("bilinmeyen:1b") == 0 and f(None) == 0 and f("") == 0


# --- oncelik sirasi (_api_options) --------------------------------------------------------

async def test_options_precedence_request_then_model_then_connection_then_global_then_catalog(monkeypatch):
    opts = ollama_openai._api_options
    monkeypatch.setattr(config, "API_NUM_CTX", 12345)
    async with database.async_session_maker() as db:
        # model sozlugu, baglanti degerinden once gelir
        assert (await opts(db, "gemma4:26b", None, {"num_ctx": 99999}))["num_ctx"] == 262144
        # istemcinin gonderdigi num_ctx hepsinden once gelir
        assert (await opts(db, "gemma4:26b", 4096, {"num_ctx": 99999}))["num_ctx"] == 4096
        # sozlukte olmayan model: baglanti degeri
        assert (await opts(db, "bilinmeyen:1b", None, {"num_ctx": 99999}))["num_ctx"] == 99999
        # baglantida deger yoksa: global API_NUM_CTX
        assert (await opts(db, "bilinmeyen:1b", None, {}))["num_ctx"] == 12345
        assert (await opts(db, "bilinmeyen:1b", None, None))["num_ctx"] == 12345
        # global 0 ise: model katalogu
        monkeypatch.setattr(config, "API_NUM_CTX", 0)
        db.add(ModelCatalog(ollama_name="kat:1b", num_ctx=777, num_gpu=9, tune_auto=False))
        await db.commit()
        assert await opts(db, "kat:1b", None, None) == {"num_ctx": 777, "num_gpu": 9}
        # hicbiri yoksa Ollama varsayilani: num_ctx hic gonderilmez
        assert await opts(db, "yok:1b", None, None) == {}


async def test_catalog_num_gpu_is_not_applied_when_the_model_map_changes_the_context():
    async with database.async_session_maker() as db:
        db.add(ModelCatalog(ollama_name="gpt-oss:20b", num_ctx=8192, num_gpu=20, tune_auto=False))
        await db.commit()
        o = await ollama_openai._api_options(db, "gpt-oss:20b", None, None)
    assert o == {"num_ctx": 131072}          # 8192'e gore hesaplanan katman sayisi 128k'ya uygulanmaz


# --- /v1/chat/completions ---------------------------------------------------------------------

class Capture:
    def __init__(self):
        self.bodies = []

    async def __call__(self, request: httpx.Request):
        self.bodies.append(json.loads(request.content))
        if json.loads(request.content).get("stream"):
            lines = [{"message": {"content": "ok"}, "done": False},
                     {"message": {"content": ""}, "done": True, "prompt_eval_count": 1, "eval_count": 1}]
            return httpx.Response(200, content=("\n".join(json.dumps(x) for x in lines) + "\n").encode())
        return httpx.Response(200, json={"message": {"content": "ok"}, "prompt_eval_count": 1, "eval_count": 1})


@pytest.fixture
async def chat_env(monkeypatch):
    model_gate._reset_for_tests()
    cap = Capture()

    async def small(client, name):
        return 1e9                                   # kucuk model: GPU kapisina girmez

    monkeypatch.setattr(model_gate, "_model_size", small)
    monkeypatch.setattr(ollama_openai, "_load_connections", lambda: [
        {"id": "__local_default__", "name": "Yerel", "is_local": True, "is_default": True, "enabled": True,
         "base_url": "http://fake-ollama:11434", "num_ctx": 50000}])
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: REAL(transport=httpx.MockTransport(cap), **kw))
    raw = "loc_" + secrets.token_urlsafe(24)
    async with database.async_session_maker() as s:
        u = User(username="ctxuser", pass_hash="x", role="user")
        s.add(u)
        await s.flush()
        s.add(ApiKey(user_id=u.id, name="k", key_hash=_hash_key(raw), scopes=""))
        await s.commit()
    client = REAL(transport=httpx.ASGITransport(app=app), base_url="http://t",
                  headers={"Authorization": f"Bearer {raw}"})
    yield cap, client
    await client.aclose()
    model_gate._reset_for_tests()


def chat(c, model, **extra):
    return c.post(CHAT, json={"model": model, "messages": [{"role": "user", "content": "x"}], **extra})


@pytest.mark.parametrize("model,expected", [
    ("gemma4:26b", 262144), ("gpt-oss:20b", 131072),
    ("qwen4:latest", 131072), ("qwen4", 131072), ("qwen4-512k:latest", 524288),
    ("bilinmeyen:1b", 50000),                      # sozlukte yok -> baglanti degeri
])
async def test_chat_endpoint_sends_the_per_model_context_to_ollama(chat_env, model, expected):
    cap, c = chat_env
    assert (await chat(c, model)).status_code == 200
    assert cap.bodies[0]["options"]["num_ctx"] == expected


async def test_chat_endpoint_stream_and_request_override(chat_env):
    cap, c = chat_env
    assert (await chat(c, "gemma4:26b", stream=True)).status_code == 200
    assert cap.bodies[0]["options"]["num_ctx"] == 262144               # akisli yol ayni yuku kullanir
    assert (await chat(c, "gemma4:26b", num_ctx=8192)).status_code == 200
    assert cap.bodies[1]["options"]["num_ctx"] == 8192                 # istemci istegi her seyden once


# --- Ollama proxy ---------------------------------------------------------------------------------

def stream_json(payload: dict) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "application/json"},
                          stream=httpx.ByteStream(json.dumps(payload).encode()))


@pytest.fixture
async def proxy_env(monkeypatch):
    model_gate._reset_for_tests()
    seen = []

    async def handler(request: httpx.Request):
        seen.append((request.url.path, json.loads(request.content) if request.content else None))
        return stream_json({"message": {"content": "ok"}, "done": True})

    async def small(client, name):
        return 1e9

    monkeypatch.setattr(model_gate, "_model_size", small)
    monkeypatch.setattr(ollama_proxy, "_load_connections", lambda: [
        {"id": "yerel", "is_local": True, "enabled": True, "api_key": "k", "base_url": "http://fake-ollama:11434",
         "num_ctx": 50000}])
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: REAL(transport=httpx.MockTransport(handler), **kw))
    app.dependency_overrides[auth_v2.require_admin] = lambda: User(id=1, username="a", pass_hash="x", role="admin")
    client = REAL(transport=httpx.ASGITransport(app=app), base_url="http://t")
    yield seen, client
    await client.aclose()
    app.dependency_overrides.clear()
    model_gate._reset_for_tests()


def via_proxy(c, path, body):
    return c.post(f"/api/v2/ollama/proxy/yerel/{path}", headers={"Authorization": "Bearer k"}, json=body)


async def test_proxy_applies_the_per_model_context(proxy_env):
    seen, c = proxy_env
    assert (await via_proxy(c, "api/chat", {"model": "gemma4:26b", "messages": []})).status_code == 200
    assert (await via_proxy(c, "api/generate", {"model": "qwen4:latest", "prompt": "x"})).status_code == 200
    assert (await via_proxy(c, "api/chat", {"model": "bilinmeyen:1b", "messages": []})).status_code == 200
    assert [b["options"]["num_ctx"] for _p, b in seen] == [262144, 131072, 50000]


async def test_proxy_keeps_the_clients_own_context_and_skips_other_paths(proxy_env):
    seen, c = proxy_env
    await via_proxy(c, "api/chat", {"model": "gemma4:26b", "messages": [], "options": {"num_ctx": 2048, "temperature": 0.1}})
    await via_proxy(c, "api/embed", {"model": "gemma4:26b", "input": "x"})
    assert seen[0][1]["options"] == {"num_ctx": 2048, "temperature": 0.1}
    assert "options" not in seen[1][1]                                 # embed yolunda baglam eklenmez
