"""derin_analiz icin uygulamanin OpenAI uyumlu sohbet ucuna istemci (FastMCP'den bagimsiz; test edilebilir).

Istek dogrudan Ollama'ya degil uygulamanin API'sine gider; boylece GPU kapisindan (kuyruk) gecer.

Ortam degiskenleri:
  LOCALAGENT_API_BASE  (vars. http://127.0.0.1:9000)
  LOCALAGENT_API_KEY   (loc_... kisisel API anahtari; yoksa "yapilandirilmamis" metni doner)
"""
import os

import httpx

CHAT_PATH = "/api/v2/openai/v1/chat/completions"
NOT_CONFIGURED = "Derin analiz yapılandırılmamış: LOCALAGENT_API_KEY tanımlı değil."


def _detail(r: httpx.Response) -> str:
    try:
        data = r.json()
    except ValueError:
        return r.text[:200]
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
        if data.get("detail"):
            return str(data["detail"])
    return r.text[:200]


async def chat(model: str, prompt: str, *, transport=None) -> str:
    """Tek atimlik sohbet. Hatalari istisna degil, arac cikti metni olarak dondurur."""
    key = os.getenv("LOCALAGENT_API_KEY", "").strip()
    if not key:
        return NOT_CONFIGURED
    base = os.getenv("LOCALAGENT_API_BASE", "http://127.0.0.1:9000").rstrip("/")
    body = {"model": model, "stream": False,
            "messages": [{"role": "user", "content": prompt}]}
    # 120B buyuk olcude CPU'da calisir ve sirada beklenebilir: okuma suresi uzun.
    timeout = httpx.Timeout(connect=10.0, read=3600.0, write=60.0, pool=10.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
            r = await client.post(f"{base}{CHAT_PATH}", json=body,
                                  headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError as e:
        return f"Uygulama API'sine ulaşılamadı ({base}): {e}"
    if r.status_code == 503:
        return f"[Sırada bekleme süresi doldu] {_detail(r)}"
    if r.status_code != 200:
        return f"[API hatası {r.status_code}] {_detail(r)}"
    try:
        return (r.json()["choices"][0]["message"].get("content") or "").strip()
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return "[API geçersiz yanıt verdi]"
