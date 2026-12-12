"""derin_analiz'in uygulama API'sine istemcisi (mcp/api_chat.py)."""
import json
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "mcp"))
import api_chat  # noqa: E402


def ok(content="cevap"):
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": content}}]})


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("LOCALAGENT_API_BASE", "http://app:9000/")
    monkeypatch.setenv("LOCALAGENT_API_KEY", "loc_secret")


async def test_not_configured_without_key(monkeypatch):
    monkeypatch.delenv("LOCALAGENT_API_KEY")
    assert await api_chat.chat("m", "p") == api_chat.NOT_CONFIGURED


async def test_request_shape_and_stripped_answer():
    seen = []

    def handler(request):
        seen.append(request)
        return ok("  cevap  ")

    out = await api_chat.chat("gpt-oss:120b", "soru", transport=httpx.MockTransport(handler))
    req = seen[0]
    assert out == "cevap"
    assert str(req.url) == "http://app:9000/api/v2/openai/v1/chat/completions"
    assert req.headers["authorization"] == "Bearer loc_secret"
    body = json.loads(req.content)
    assert body == {"model": "gpt-oss:120b", "stream": False,
                    "messages": [{"role": "user", "content": "soru"}]}


async def test_default_base_url(monkeypatch):
    monkeypatch.delenv("LOCALAGENT_API_BASE")
    urls = []

    def handler(request):
        urls.append(str(request.url))
        return ok()

    await api_chat.chat("m", "p", transport=httpx.MockTransport(handler))
    assert urls == ["http://127.0.0.1:9000/api/v2/openai/v1/chat/completions"]


async def test_queue_timeout_503_is_reported_as_text():
    body = {"error": {"message": "Sırada bekleme süresi doldu (300 sn). Daha sonra tekrar deneyin.",
                      "type": "queue_timeout"}}
    out = await api_chat.chat("m", "p", transport=httpx.MockTransport(
        lambda r: httpx.Response(503, json=body, headers={"Retry-After": "30"})))
    assert out.startswith("[Sırada bekleme süresi doldu]") and "300 sn" in out


@pytest.mark.parametrize("status,payload,expected", [
    (401, {"detail": "Geçersiz API anahtari."}, "[API hatası 401] Geçersiz API anahtari."),
    (502, {"detail": "Ollama hatasi 500: x"}, "[API hatası 502] Ollama hatasi 500: x"),
    (500, "düz metin", "[API hatası 500] düz metin"),
])
async def test_other_errors_are_text(status, payload, expected):
    resp = httpx.Response(status, json=payload) if isinstance(payload, dict) else httpx.Response(status, text=payload)
    assert await api_chat.chat("m", "p", transport=httpx.MockTransport(lambda r: resp)) == expected


async def test_connection_error_is_text():
    def handler(request):
        raise httpx.ConnectError("refused")

    out = await api_chat.chat("m", "p", transport=httpx.MockTransport(handler))
    assert "ulaşılamadı" in out and "http://app:9000" in out


@pytest.mark.parametrize("resp", [
    httpx.Response(200, text="<html>bad gateway</html>"),
    httpx.Response(200, json={"choices": []}),
    httpx.Response(200, json={"no": "choices"}),
    httpx.Response(200, json=["liste"]),
])
async def test_invalid_success_bodies_do_not_crash(resp):
    out = await api_chat.chat("m", "p", transport=httpx.MockTransport(lambda r: resp))
    assert out == "[API geçersiz yanıt verdi]"


async def test_null_content_becomes_empty_string():
    out = await api_chat.chat("m", "p", transport=httpx.MockTransport(lambda r: ok(None)))
    assert out == ""
