"""yerel-ollama MCP sunucusunun arac kumesi ve kalan araclarin davranisi."""
import json
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "mcp"))
import ollama_mcp  # noqa: E402

REAL_CLIENT = httpx.AsyncClient


def _patch_http(monkeypatch, handler, seen=None):
    def factory(**kw):
        kw.pop("transport", None)

        def wrapped(request):
            if seen is not None:
                seen.append(request)
            return handler(request)
        return REAL_CLIENT(transport=httpx.MockTransport(wrapped), **kw)
    monkeypatch.setattr(httpx, "AsyncClient", factory)


async def test_only_the_three_wanted_tools_are_registered():
    tools = await ollama_mcp.mcp.list_tools()
    assert sorted(t.name for t in tools) == ["derin_analiz", "generate_image", "modelleri_listele"]


@pytest.mark.parametrize("name", ["genel_sohbet", "kod_yaz", "web_ara", "yerel_sohbet", "uzaktan_sohbet",
                                  "uzaktan_modelleri_listele", "_load_remote_connection", "_list_remote_models",
                                  "CHAT_MODEL", "CODER_MODEL", "_chat", "KEEP_ALIVE"])
def test_removed_pieces_are_really_gone(name):
    assert not hasattr(ollama_mcp, name)


def test_every_registered_tool_has_a_description_for_the_model():
    import asyncio
    for t in asyncio.run(ollama_mcp.mcp.list_tools()):
        assert (t.description or "").strip(), t.name


async def test_derin_analiz_goes_through_the_apps_api_with_the_reasoner_model(monkeypatch):
    seen = {}

    async def fake_chat(model, prompt, *, transport=None):
        seen.update(model=model, prompt=prompt)
        return "sonuc"

    monkeypatch.setattr(ollama_mcp.api_chat, "chat", fake_chat)
    assert await ollama_mcp.derin_analiz("neden?", "kisa baglam") == "sonuc"
    assert seen["model"] == ollama_mcp.REASONER_MODEL == "qwen4:latest"
    assert seen["prompt"] == "BAGLAM:\nkisa baglam\n\nSORU/GOREV:\nneden?"
    assert await ollama_mcp.derin_analiz("yalniz soru") == "sonuc" and seen["prompt"] == "yalniz soru"


async def test_derin_analiz_never_calls_ollama_directly(monkeypatch):
    urls = []

    def handler(request):
        urls.append(str(request.url))
        return httpx.Response(200, json={"choices": [{"message": {"content": "<think>x</think>cevap"}}]})

    _patch_http(monkeypatch, handler)
    monkeypatch.setenv("LOCALAGENT_API_KEY", "loc_x")
    monkeypatch.setenv("LOCALAGENT_API_BASE", "http://app:9000")
    assert await ollama_mcp.derin_analiz("soru") == "cevap"            # dusunme blogu ayiklanir
    assert urls == ["http://app:9000/api/v2/openai/v1/chat/completions"]
    assert not any(":11434" in u or u.endswith("/api/chat") for u in urls)


async def test_derin_analiz_without_key_says_not_configured(monkeypatch):
    monkeypatch.delenv("LOCALAGENT_API_KEY", raising=False)
    out = await ollama_mcp.derin_analiz("soru")
    assert "yapılandırılmamış" in out and "LOCALAGENT_API_KEY" in out


async def test_derin_analiz_reports_queue_timeout_as_text(monkeypatch):
    body = {"error": {"message": "Sırada bekleme süresi doldu (300 sn).", "type": "queue_timeout"}}
    _patch_http(monkeypatch, lambda r: httpx.Response(503, json=body))
    monkeypatch.setenv("LOCALAGENT_API_KEY", "loc_x")
    out = await ollama_mcp.derin_analiz("soru")
    assert out.startswith("[Sırada bekleme süresi doldu]")


async def test_derin_analiz_empty_reply_is_marked(monkeypatch):
    async def fake_chat(model, prompt, *, transport=None):
        return "  "

    monkeypatch.setattr(ollama_mcp.api_chat, "chat", fake_chat)
    assert await ollama_mcp.derin_analiz("soru") == "[Bos yanit]"


async def test_modelleri_listele_shows_disk_and_memory(monkeypatch):
    def handler(r):
        if r.url.path.endswith("/api/tags"):
            return httpx.Response(200, json={"models": [{"name": "a:1", "size": 5_000_000_000},
                                                        {"name": "b:2", "size": 14_000_000_000}]})
        return httpx.Response(200, json={"models": [{"name": "a:1", "size_vram": 4_000_000_000}]})

    _patch_http(monkeypatch, handler)
    out = await ollama_mcp.modelleri_listele()
    assert "DISKTE:" in out and "a:1 (5.0 GB)" in out and "b:2 (14.0 GB)" in out
    assert "BELLEKTE:" in out and "a:1 (VRAM: 4.0 GB)" in out


async def test_modelleri_listele_with_nothing_loaded(monkeypatch):
    def handler(r):
        if r.url.path.endswith("/api/tags"):
            return httpx.Response(200, json={"models": []})
        return httpx.Response(200, json={"models": []})

    _patch_http(monkeypatch, handler)
    assert "BELLEKTE: (yok)" in await ollama_mcp.modelleri_listele()


async def test_modelleri_listele_when_ollama_is_down_returns_text(monkeypatch):
    def handler(r):
        raise httpx.ConnectError("refused")

    _patch_http(monkeypatch, handler)
    out = await ollama_mcp.modelleri_listele()
    assert "Ollama'ya erisilemedi" in out


def _conns(tmp_path, monkeypatch, items):
    (tmp_path / "ollama_connections.json").write_text(json.dumps(items), encoding="utf-8")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))


def test_resolve_connection_default_and_local_marker(monkeypatch):
    monkeypatch.setattr(ollama_mcp, "OLLAMA_CONNECTION_ID", "")
    assert ollama_mcp._resolve_connection() == (ollama_mcp.OLLAMA_HOST.rstrip("/"), None)
    monkeypatch.setattr(ollama_mcp, "OLLAMA_CONNECTION_ID", "__local_default__")
    assert ollama_mcp._resolve_connection() == (ollama_mcp.OLLAMA_HOST.rstrip("/"), None)


def test_resolve_connection_remote_goes_through_the_proxy_with_its_key(monkeypatch, tmp_path):
    _conns(tmp_path, monkeypatch, [{"id": "abc", "is_local": False, "base_url": "http://10.0.0.5:11434", "api_key": "k"}])
    monkeypatch.setattr(ollama_mcp, "OLLAMA_CONNECTION_ID", "abc")
    monkeypatch.setattr(ollama_mcp, "OLLAMA_PROXY_FORCE", True)
    url, key = ollama_mcp._resolve_connection()
    assert url == f"https://{ollama_mcp.OLLAMA_PROXY_DOMAIN}{ollama_mcp.OLLAMA_PROXY_PATH}/abc" and key == "k"
    monkeypatch.setattr(ollama_mcp, "OLLAMA_PROXY_FORCE", False)
    assert ollama_mcp._resolve_connection() == ("http://10.0.0.5:11434", "k")


def test_resolve_connection_unknown_or_broken_file_falls_back_to_local(monkeypatch, tmp_path):
    _conns(tmp_path, monkeypatch, [{"id": "abc", "is_local": False}])
    monkeypatch.setattr(ollama_mcp, "OLLAMA_CONNECTION_ID", "yok")
    assert ollama_mcp._resolve_connection() == (ollama_mcp.OLLAMA_HOST.rstrip("/"), None)
    (tmp_path / "ollama_connections.json").write_text("{bozuk", encoding="utf-8")
    monkeypatch.setattr(ollama_mcp, "OLLAMA_CONNECTION_ID", "abc")
    assert ollama_mcp._resolve_connection() == (ollama_mcp.OLLAMA_HOST.rstrip("/"), None)
