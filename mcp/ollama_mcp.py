"""Yerel Ollama MCP sunucusu — Claude/OpenCode'dan yerel modellere ve gorsel uretime erisim.

Claude Desktop / Cowork / OpenCode'a stdio MCP olarak eklenir (bkz. mcp/README.md).
Araclar (yalnizca 3 tane):
  * derin_analiz      → MCP_REASONER_MODEL (vars. qwen4:latest) — YAVAS ama guclu;
                        uygulamanin API'sinden (GPU kuyrugu) gecer, LOCALAGENT_API_KEY gerekir
  * modelleri_listele → diskteki + bellekte yuklu Ollama modelleri
  * generate_image    → yerel ComfyUI ile gorsel uretir (LOCALAGENT_API_KEY gerekir)

Ortam degiskenleri:
  OLLAMA_HOST          (vars. http://127.0.0.1:11434)
  MCP_REASONER_MODEL   (vars. qwen4:latest)
  OLLAMA_CONNECTION_ID (opsiyonel) → data/ollama_connections.json'daki baglanti
  LOCALAGENT_API_BASE / LOCALAGENT_API_KEY / IMAGE_SAVE_ROOTS

Kurulum: .venv icine `pip install "mcp[cli]"` (requirements.txt icinde).

DIKKAT: Bu modulde `from __future__ import annotations` KULLANMA —
mcp SDK (<=1.x) FastMCP tool kaydinda annotation'lari dogrudan sinif olarak
sorgular (issubclass(param.annotation, Context)); string annotation'lar
TypeError ile tum arac kaydini cokertir.
"""
import json
import os
import re
import secrets
import urllib.parse
from pathlib import Path

import httpx
from mcp.server.fastmcp import FastMCP, Image

import api_chat
import image_client

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")
REASONER_MODEL = os.getenv("MCP_REASONER_MODEL", "qwen4:latest")

# Uzak baglanti env'si: "__local_default__" veya bos ise yerel Ollama kullanilir.
OLLAMA_CONNECTION_ID = os.getenv("OLLAMA_CONNECTION_ID", "").strip()
OLLAMA_PROXY_DOMAIN = os.getenv("OLLAMA_PROXY_DOMAIN", "api.rorcun.com")
OLLAMA_PROXY_PATH = os.getenv("OLLAMA_PROXY_PATH", "/ollama")
OLLAMA_PROXY_FORCE = os.getenv("OLLAMA_PROXY_FORCE", "true").lower() == "true"


def _data_dir() -> Path:
    # Panel DATA_DIR'i ile ayni konum; env yoksa proje/data.
    base = Path(__file__).resolve().parent.parent
    return Path(os.getenv("DATA_DIR", str(base / "data")))


def _default_host() -> str:
    return OLLAMA_HOST.rstrip("/")


def _proxy_url(connection_id: str) -> str:
    return f"https://{OLLAMA_PROXY_DOMAIN}{OLLAMA_PROXY_PATH}/{connection_id}"


def _resolve_connection() -> tuple[str, str | None]:
    """Aktif baglanti (base_url/proxy_url, api_key) dondurur.

    Yerel default disindaki baglantilar icin api.rorcun.com/ollama uzerinden
    guvenli proxy kullanilir; gercek Ollama endpoint'i hicbir zaman disari
    acilmaz. API key olmadan proxy 401 doner ve Ollama'ya baglanti baslamaz.
    """
    if not OLLAMA_CONNECTION_ID or OLLAMA_CONNECTION_ID == "__local_default__":
        return _default_host(), None
    conns_file = _data_dir() / "ollama_connections.json"
    try:
        items = json.loads(conns_file.read_text(encoding="utf-8"))
        for item in items:
            if item.get("id") == OLLAMA_CONNECTION_ID:
                api_key = item.get("api_key") or None
                if OLLAMA_PROXY_FORCE and not item.get("is_local"):
                    return _proxy_url(item["id"]), api_key
                base = item.get("base_url", _default_host()).rstrip("/")
                return base, api_key
    except Exception:
        pass
    return _default_host(), None


# 120B buyuk olcude CPU'da calisir — uzun okuma zaman asimi sart.
_TIMEOUT = httpx.Timeout(connect=10.0, read=3600.0, write=60.0, pool=10.0)

mcp = FastMCP("yerel-ollama")


def _strip_thinking(text: str) -> str:
    """Reasoning modellerin <think>...</think> bloklarini ayikla."""
    if "<think>" in text:
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
        text = re.sub(r"<think>.*$", "", text, flags=re.S)
    return text.strip()


@mcp.tool()
async def derin_analiz(soru: str, baglam: str = "") -> str:
    """En guclu yerel modelle derin analiz (uygulamanin GPU kuyrugundan gecer).

    Karmasik analiz, cok adimli planlama, zor matematik/mantik sorulari icin.
    UYARI: Model buyuk olcude CPU'da calisabilir — yanit DAKIKALAR surebilir; baska bir
    model ya da gorsel isi surerken sirada beklemesi gerekebilir (en cok birkac dakika,
    sonra "Sirada bekleme suresi doldu" doner). Basit sorular icin bunu KULLANMA.

    Args:
        soru: Analiz edilecek soru/gorev.
        baglam: (opsiyonel) Ilgili arka plan bilgisi, veri veya kod.
    """
    prompt = soru if not baglam else f"BAGLAM:\n{baglam}\n\nSORU/GOREV:\n{soru}"
    text = await api_chat.chat(REASONER_MODEL, prompt)
    return _strip_thinking(text) or "[Bos yanit]"


@mcp.tool()
async def modelleri_listele() -> str:
    """Ortak varsayılan Ollama bağlantısındaki diskteki ve bellekteki modelleri listeler."""
    out = []
    host, key = _resolve_connection()
    headers = {}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(f"{host}/api/tags", headers=headers)
            r.raise_for_status()
            out.append("DISKTE:")
            for m in r.json().get("models", []):
                size_gb = (m.get("size", 0) or 0) / 1e9
                out.append(f"  - {m.get('name')} ({size_gb:.1f} GB)")
            r2 = await client.get(f"{host}/api/ps", headers=headers)
            if r2.status_code == 200:
                running = r2.json().get("models", [])
                out.append("BELLEKTE:" if running else "BELLEKTE: (yok)")
                for m in running:
                    vram_gb = (m.get("size_vram", 0) or 0) / 1e9
                    out.append(f"  - {m.get('name')} (VRAM: {vram_gb:.1f} GB)")
    except Exception as e:
        return f"Ollama'ya erisilemedi ({host}): {e}"
    return "\n".join(out)


@mcp.tool(structured_output=False)
async def generate_image(prompt: str, preset: str = "auto", aspect: str | None = None,
                         quality: str = "quality", delivery: str | None = None,
                         save_dir: str | None = None) -> list:
    """Yerel ComfyUI ile görsel üretir (Z-Image, Qwen-Image 2.1…).

    prompt: görselin tarifi (istenen dilde; ayrı bir uzman model prompt'u yazar).
    preset: 'auto' (önerilen) ya da zimage/qwen/qwen21/juggernaut — izin yoksa hata döner.
    aspect: 1:1, 3:4, 4:3, 16:9, 9:16. quality: fast | quality | max.
    delivery: file | inline | both (boşsa API anahtarının profili).
    save_dir: yalnızca IMAGE_SAVE_ROOTS içindeki klasörlere yazılır; boşsa dosya yazılmaz.
    Dönüş: her zaman metin (URL, seed, preset); inline/both ise ek olarak önizleme görseli.
    """
    res = await image_client.generate(prompt, preset=preset, aspect=aspect, quality=quality,
                                      delivery=delivery, save_dir=save_dir)
    out: list = [res.text]
    if res.preview:
        out.append(Image(data=res.preview, format="webp"))
    return out


class _BearerGuard:
    """HTTP modunda tek anahtarli kimlik dogrulama (ASGI sarmalayici).

    Kabul edilen iki bicim:
      * Authorization: Bearer <MCP_TOKEN>   (header destekleyen istemciler)
      * ...?token=<MCP_TOKEN>               (yalniz URL girilebilen istemciler,
                                             orn. claude.ai custom connector)
    /healthz yolu MUAF tutulur (panel/Caddy saglik kontrolleri anahtarsiz
    calisir; yanit hassas bilgi icermez).

    Kullanici kaydi/oturum yonetimi YOKTUR ve gerekmez — sunucunun tek sahibi
    var; anahtar, HTTPS/VPN uzerinden tasindigi surece yeterlidir.
    """

    HEALTH_PATH = "/healthz"

    def __init__(self, app, token: str):
        self._app = app
        self._token = token

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            path = scope.get("path", "")
            if path != self.HEALTH_PATH:
                ok = False
                expected = "Bearer " + self._token
                for k, v in scope.get("headers") or []:
                    if k == b"authorization":
                        try:
                            ok = secrets.compare_digest(v.decode("utf-8"), expected)
                        except Exception:
                            ok = False
                        break
                if not ok:
                    qs = urllib.parse.parse_qs(
                        (scope.get("query_string") or b"").decode("utf-8", "replace"))
                    tok = (qs.get("token") or [""])[0]
                    ok = bool(tok) and secrets.compare_digest(tok, self._token)
                if not ok:
                    await send({"type": "http.response.start", "status": 401,
                                "headers": [(b"content-type", b"text/plain; charset=utf-8"),
                                            (b"www-authenticate", b"Bearer")]})
                    await send({"type": "http.response.body",
                                "body": b"Unauthorized: MCP_TOKEN gerekli"})
                    return
        await self._app(scope, receive, send)


if __name__ == "__main__":
    # Taşıma modu:
    #   stdio (varsayilan) — Claude Desktop dosyayi kendisi baslatir, port yok.
    #   http              — Streamable HTTP sunucusu (uzaktan erisim icin).
    #                       MCP_HOST/MCP_PORT ile dinleme adresi secilir,
    #                       MCP_TOKEN ile tek anahtarli auth uygulanir.
    transport = os.getenv("MCP_TRANSPORT", "stdio").lower()
    if transport in ("http", "streamable-http"):
        host = os.getenv("MCP_HOST", "127.0.0.1")
        port = int(os.getenv("MCP_PORT", "8765"))
        token = os.getenv("MCP_TOKEN", "").strip()
        if not token and host not in ("127.0.0.1", "localhost", "::1"):
            raise SystemExit(
                "HATA: MCP_TOKEN tanimlamadan 127.0.0.1 disina acilamaz.\n"
                "Anahtar uretmek icin: python -c \"import secrets; print(secrets.token_urlsafe(32))\""
            )
        mcp.settings.host = host
        mcp.settings.port = port
        app = mcp.streamable_http_app()

        # Saglik ucu: panel/Caddy izleme icin token'siz GET /healthz.
        # Ollama erisilebilirligini de raporlar (bagimlilik durumu tek bakista).
        # NOT: Route, guard sarmalamasindan ONCE eklenir (guard'in router'i yok).
        from starlette.responses import JSONResponse
        from starlette.routing import Route

        async def _healthz(request):
            ollama_ok = False
            active_host = _default_host()
            try:
                host, key = _resolve_connection()
                active_host = host
                headers = {"Authorization": f"Bearer {key}"} if key else {}
                async with httpx.AsyncClient(timeout=3.0) as client:
                    rr = await client.get(f"{host}/api/tags", headers=headers)
                    ollama_ok = (rr.status_code == 200)
            except Exception:
                pass
            return JSONResponse({"status": "ok", "service": "yerel-ollama-mcp",
                                 "ollama": ollama_ok, "host": active_host,
                                 "tools": 3})

        app.router.routes.append(Route("/healthz", _healthz, methods=["GET"]))

        if token:
            app = _BearerGuard(app, token)

        import uvicorn
        print(f"MCP HTTP: http://{host}:{port}/mcp  (auth: {'ACIK' if token else 'KAPALI — yalniz localhost'})")
        print(f"Saglik:   http://{host}:{port}/healthz")
        uvicorn.run(app, host=host, port=port, log_level="info")
    else:
        mcp.run()
