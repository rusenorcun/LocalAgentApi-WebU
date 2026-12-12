import httpx
import pytest

from server import database
from server.auth_v2 import current_user
from server.database import User
from server.main import app
from server.routers import translate as tr


async def make_user(name="tuser"):
    async with database.async_session_maker() as s:
        u = User(username=name, pass_hash="x", role="user")
        s.add(u)
        await s.commit()
        return u


@pytest.fixture
def client_as():
    def _as(user):
        app.dependency_overrides[current_user] = lambda: user
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    yield _as
    app.dependency_overrides.clear()


def test_system_prompt_names_languages():
    p = tr.system_prompt("tr", "en")
    assert "from Turkish into English" in p
    assert "from" not in tr.system_prompt("auto", "tr").split("into")[0].split("text")[-1]


def test_split_chunks_keeps_text_and_limit():
    text = "\n\n".join(f"Paragraf {i}. " + "kelime " * 80 for i in range(20))
    chunks = tr.split_chunks(text, 1000)
    assert len(chunks) > 1 and "".join(chunks) == text
    assert all(len(c) <= 1000 for c in chunks)
    long_word_text = "a " * 3000
    assert "".join(tr.split_chunks(long_word_text, 500)) == long_word_text


def test_short_text_single_chunk():
    assert tr.split_chunks("merhaba") == ["merhaba"]


async def test_requires_auth():
    app.dependency_overrides.clear()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/api/v2/translate", json={"text": "a", "target": "en"})
    assert r.status_code in (401, 403)


async def test_translate_ok(client_as, monkeypatch):
    seen = {}

    async def fake_chunk(model, system, text, transport=None):
        seen.update(model=model, system=system, text=text)
        return "Hello"

    monkeypatch.setattr(tr, "_translate_chunk", fake_chunk)
    u = await make_user()
    async with client_as(u) as c:
        r = await c.post("/api/v2/translate",
                         json={"text": "Merhaba", "source": "tr", "target": "en", "model": "m:1"})
    assert r.status_code == 200
    assert r.json() == {"translation": "Hello", "model": "m:1"}
    assert seen["model"] == "m:1" and "Turkish" in seen["system"] and seen["text"] == "Merhaba"


async def test_rejects_bad_language_and_empty(client_as):
    u = await make_user("t2")
    async with client_as(u) as c:
        assert (await c.post("/api/v2/translate", json={"text": "a", "target": "xx"})).status_code == 422
        assert (await c.post("/api/v2/translate", json={"text": "a", "source": "xx", "target": "en"})).status_code == 422
        assert (await c.post("/api/v2/translate", json={"text": "   ", "target": "en"})).status_code == 422
        assert (await c.post("/api/v2/translate", json={"text": "x" * 9000, "target": "en"})).status_code == 422


async def test_model_error_maps_to_502(client_as, monkeypatch):
    async def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(tr, "_translate_chunk", boom)
    u = await make_user("t3")
    async with client_as(u) as c:
        r = await c.post("/api/v2/translate", json={"text": "a", "target": "en", "model": "m"})
    assert r.status_code == 502


async def test_options_lists_models_and_default(client_as, monkeypatch):
    async def fake_installed(transport=None):
        return ["gemma4:26b", "qwen3.8:latest"]

    monkeypatch.setattr(tr, "_installed", fake_installed)
    u = await make_user("t4")
    async with client_as(u) as c:
        r = await c.get("/api/v2/translate/options")
    b = r.json()
    assert r.status_code == 200
    assert b["default_model"] == "gemma4:26b" and b["recommended_installed"] is False
    assert b["languages"][0] == {"code": "tr", "name": "Türkçe"}
    assert b["languages"][1]["code"] == "en"


@pytest.mark.parametrize("text,code", [
    ("Bugün hava çok güzel, yürüyüşe çıkalım mı?", "tr"),
    ("The weather is very nice today and we should go for a walk.", "en"),
    ("Das ist ein sehr schöner Tag und ich gehe mit dir spazieren.", "de"),
    ("Je ne sais pas pourquoi vous êtes dans la maison avec nous.", "fr"),
    ("Hoy es un día muy bonito y quiero salir con mis amigos.", "es"),
    ("Сегодня очень хорошая погода, пойдём гулять", "ru"),
    ("今日はとても天気がいいですね", "ja"),
    ("오늘 날씨가 정말 좋네요", "ko"),
    ("今天天气很好", "zh"),
    ("مرحبا كيف حالك اليوم", "ar"),
])
def test_detect_language(text, code):
    assert tr.detect_language(text) == code


def test_detect_language_unknown():
    assert tr.detect_language("12345 !!!") is None


async def test_translate_returns_detected_only_for_auto(client_as, monkeypatch):
    async def fake_chunk(model, system, text, transport=None):
        return "Hello"

    monkeypatch.setattr(tr, "_translate_chunk", fake_chunk)
    u = await make_user("t5")
    async with client_as(u) as c:
        auto = await c.post("/api/v2/translate", json={"text": "Bugün hava çok güzel", "target": "en", "model": "m"})
        fixed = await c.post("/api/v2/translate",
                             json={"text": "Bugün hava çok güzel", "source": "tr", "target": "en", "model": "m"})
    assert auto.json()["detected"] == "tr"
    assert "detected" not in fixed.json()
