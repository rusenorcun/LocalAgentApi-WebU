import base64
import io
import json
import os
import sys
from pathlib import Path

import httpx
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "mcp"))
import image_client  # noqa: E402


def webp_b64():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8)).save(buf, "WEBP")
    return base64.b64encode(buf.getvalue()).decode()


def done_body(**kw):
    b = {"id": "j" * 32, "status": "done", "seed": 7, "preset": "zimage", "width": 1024, "height": 1024,
         "title": "Kedi", "url": "/api/v2/openai/v1/images/" + "j" * 32 + "/file",
         "preview_url": "/api/v2/openai/v1/images/" + "j" * 32 + "/file?variant=preview"}
    b.update(kw)
    return b


def make_transport(gen_response, png=b"PNGDATA", seen=None):
    def handler(request: httpx.Request):
        if seen is not None:
            seen.append(request)
        if request.method == "POST":
            return httpx.Response(200, json=gen_response) if isinstance(gen_response, dict) \
                else gen_response
        return httpx.Response(200, content=png)
    return httpx.MockTransport(handler)


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAGENT_API_BASE", "http://srv:9000/")
    monkeypatch.setenv("LOCALAGENT_API_KEY", "loc_secret")
    monkeypatch.delenv("IMAGE_SAVE_ROOTS", raising=False)


def test_slugify():
    assert image_client.slugify("Yağmurlu İstanbul Sokağı!") == "yagmurlu-istanbul-sokagi"
    assert image_client.slugify("../../etc/passwd") == "etc-passwd"
    assert image_client.slugify("???") == "image"
    s = image_client.slugify("a" * 200)
    assert len(s) == 48 and set(s) <= set("abcdefghijklmnopqrstuvwxyz0123456789-")


def test_save_dir_is_disabled_without_roots():
    with pytest.raises(ValueError):
        image_client.safe_save_dir("images")


def test_safe_save_dir_allows_inside_and_rejects_outside(monkeypatch, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    monkeypatch.setenv("IMAGE_SAVE_ROOTS", str(root) + os.pathsep + str(tmp_path / "other"))
    assert image_client.safe_save_dir("images") == (root / "images").resolve()
    assert image_client.safe_save_dir(str(root / "a" / "b")) == (root / "a" / "b").resolve()
    for bad in ("../escape", str(tmp_path / "outside"), "images/../../escape"):
        with pytest.raises(ValueError):
            image_client.safe_save_dir(bad)


def test_write_unique_never_overwrites(tmp_path):
    d = tmp_path / "out"
    a = image_client.write_unique(d, "kedi", 7, b"1")
    b = image_client.write_unique(d, "kedi", 7, b"2")
    c = image_client.write_unique(d, "kedi", 7, b"3")
    assert [p.name for p in (a, b, c)] == ["kedi-7.png", "kedi-7-2.png", "kedi-7-3.png"]
    assert a.read_bytes() == b"1" and b.read_bytes() == b"2"


async def test_not_configured(monkeypatch):
    monkeypatch.delenv("LOCALAGENT_API_KEY")
    r = await image_client.generate("kedi")
    assert r.preview is None and "yapılandırılmamış" in r.text


async def test_inline_returns_text_and_preview():
    seen = []
    r = await image_client.generate("kedi", preset="zimage", aspect="16:9",
                                    transport=make_transport(done_body(preview_b64=webp_b64()), seen=seen))
    req = seen[0]
    assert str(req.url) == "http://srv:9000/api/v2/openai/v1/images/generations"
    assert req.headers["authorization"] == "Bearer loc_secret"
    body = json.loads(req.content)
    assert body["prompt"] == "kedi" and body["preset"] == "zimage" and body["aspect"] == "16:9"
    assert body["wait"] is True and "delivery" not in body
    assert r.preview and r.saved_path is None
    assert "http://srv:9000/api/v2/openai/v1/images/" in r.text and "seed" in r.text.lower()


async def test_file_profile_has_no_preview():
    r = await image_client.generate("kedi", delivery="file", transport=make_transport(done_body()))
    assert r.preview is None and "/file" in r.text


async def test_save_dir_writes_file_and_text_has_path(monkeypatch, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    monkeypatch.setenv("IMAGE_SAVE_ROOTS", str(root))
    t = make_transport(done_body(), png=b"PNGDATA")
    r1 = await image_client.generate("Yağmurlu sokak", save_dir="images", transport=t)
    r2 = await image_client.generate("Yağmurlu sokak", save_dir="images", transport=t)
    assert r1.saved_path.name == "yagmurlu-sokak-7.png" and r2.saved_path.name == "yagmurlu-sokak-7-2.png"
    assert r1.saved_path.read_bytes() == b"PNGDATA" and str(r1.saved_path) in r1.text


async def test_forbidden_save_dir_generates_and_writes_nothing(tmp_path):
    seen = []
    r = await image_client.generate("kedi", save_dir=str(tmp_path), transport=make_transport(done_body(), seen=seen))
    assert "Hata" in r.text and seen == []     # roots bos -> istek bile atilmaz


async def test_http_errors_become_text():
    r = await image_client.generate("kedi", transport=make_transport(
        httpx.Response(403, json={"detail": "Bu model için izniniz yok"})))
    assert "403" in r.text and "Bu model için izniniz yok" in r.text and r.preview is None
    r = await image_client.generate("kedi", transport=make_transport(
        httpx.Response(503, json={"detail": "Görsel motoru (ComfyUI) çalışmıyor"})))
    assert "Görsel motoru (ComfyUI) çalışmıyor" in r.text


async def test_running_and_error_status():
    r = await image_client.generate("kedi", transport=make_transport({"id": "abc", "status": "running"}))
    assert "abc" in r.text and r.preview is None
    r = await image_client.generate("kedi", transport=make_transport(
        {"id": "abc", "status": "error", "error": "Bu istek engellendi"}))
    assert "Bu istek engellendi" in r.text


async def test_mcp_tool_returns_text_then_image(monkeypatch):
    import ollama_mcp  # noqa: E402  (FastMCP kayit modulu)

    async def fake_generate(prompt, **kw):
        return image_client.ImageResult("hazir", base64.b64decode(webp_b64()), None)

    monkeypatch.setattr(image_client, "generate", fake_generate)
    res = await ollama_mcp.mcp.call_tool("generate_image", {"prompt": "kedi"})
    blocks = res[0] if isinstance(res, tuple) else res     # SDK surumune gore (icerik, yapisal) olabilir
    assert [b.type for b in blocks] == ["text", "image"]
    assert blocks[0].text == "hazir" and blocks[1].mimeType == "image/webp"


# --- sertlestirme: bozuk sunucu yanitlari arac cagrisini cokertmemeli -----------------

async def test_non_json_200_becomes_text():
    r = await image_client.generate("kedi", transport=make_transport(
        httpx.Response(200, content=b"<html>502</html>", headers={"content-type": "text/html"})))
    assert r.preview is None and r.text and "Traceback" not in r.text


async def test_done_without_url_becomes_text():
    r = await image_client.generate("kedi", transport=make_transport({"id": "j", "status": "done", "seed": 1}))
    assert r.preview is None and r.text


async def test_invalid_preview_base64_does_not_crash_and_keeps_text():
    r = await image_client.generate("kedi", transport=make_transport(done_body(preview_b64="%%%not-base64%%%")))
    assert r.preview is None and "/file" in r.text


async def test_download_failure_with_save_dir_becomes_text(monkeypatch, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    monkeypatch.setenv("IMAGE_SAVE_ROOTS", str(root))

    def handler(request):
        if request.method == "POST":
            return httpx.Response(200, json=done_body())
        return httpx.Response(500, json={"detail": "disk"})

    r = await image_client.generate("kedi", save_dir="images", transport=httpx.MockTransport(handler))
    assert r.saved_path is None and r.text
    assert not (root / "images").exists() or not list((root / "images").iterdir())


async def test_save_dir_that_is_a_file_becomes_text(monkeypatch, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "images").write_text("x")
    monkeypatch.setenv("IMAGE_SAVE_ROOTS", str(root))
    r = await image_client.generate("kedi", save_dir="images", transport=make_transport(done_body()))
    assert "yazılamadı" in r.text and r.saved_path is None


def test_save_dir_with_nul_byte_or_empty_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_SAVE_ROOTS", str(tmp_path))
    with pytest.raises((ValueError, OSError)):
        image_client.safe_save_dir("a\x00b")


async def test_empty_save_dir_string_means_no_write(monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_SAVE_ROOTS", str(tmp_path))
    r = await image_client.generate("kedi", save_dir="", transport=make_transport(done_body()))
    assert r.saved_path is None
