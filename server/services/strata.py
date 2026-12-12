"""Strata entegrasyonu: ana makinedeki Strata sunucularini (OpenAI uyumlu /v1) Ollama
/api/chat bicimiyle kullanilabilir kilar.

Neden ayri? Strata kendi motorudur (Ollama degil); modeli sohbet ve API'de
"strata/<ad>" olarak secilir (config.STRATA_MODELS). Strata ve Ollama ayni GPU'yu
paylasir ve Ollama bostaki modeli kendiliginden VRAM/RAM'den cikarmaz; bu yuzden
gecisleri GPU kapisi (model_gate) yonetir:

  * Strata modeli gerektiginde  -> Ollama'daki tum modeller keep_alive=0 ile
    bosaltilir, /api/ps'ten dustukleri beklenir, sonra Strata modeli yuklenir.
  * Ollama buyuk modeli / ComfyUI gerektiginde -> Strata modeli bosaltilir.
  * Strata STRATA_IDLE_STOP_S boyunca kullanilmazsa modeli bosaltilir.

Ollama gibi: Strata SUNUCUSU acik kalir, yalniz model yuklenir/bosaltilir (Strata'nin
POST /load ve /unload uclari; bosaltma ~3 sn, yukleme ~25 sn; bosken RAM/VRAM
neredeyse sifir). Sunucu kapaliysa ana makinedeki scripts/strata_agent.py uzerinden
baslatilir (Docker icinden Windows sureci baslatilamaz). Strata DNS-rebinding korumasi icin yalniz
"127.0.0.1" Host basligini kabul eder; istekler bu basligi tasir.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import AsyncGenerator

import httpx

from .. import config

log = logging.getLogger(__name__)

PREFIX = "strata/"

_last_used = 0.0                      # son Strata talebinin bittigi an (monotonic)
_watchdog: asyncio.Task | None = None
_ensure_lock: asyncio.Lock | None = None


class StrataError(Exception):
    pass


# ── Model adlari ─────────────────────────────────────────────────────────────

def _key(model: str | None) -> str:
    name = (model or "").strip()
    if name.endswith(":latest"):
        name = name[: -len(":latest")]
    return name


def spec(model: str | None) -> dict | None:
    if not config.STRATA_ENABLED:
        return None
    return config.STRATA_MODELS.get(_key(model))


def is_strata(model: str | None) -> bool:
    return spec(model) is not None


def models() -> list[str]:
    return list(config.STRATA_MODELS) if config.STRATA_ENABLED else []


def base_url(model: str) -> str:
    return f"{config.STRATA_HOST}:{spec(model)['port']}"


def headers(model: str) -> dict:
    return {"Host": f"127.0.0.1:{spec(model)['port']}"}


# ── Yasam dongusu ────────────────────────────────────────────────────────────

def _agent_headers() -> dict:
    try:
        token = config.STRATA_TOKEN_FILE.read_text(encoding="utf-8").strip()
    except Exception:
        raise StrataError("Strata ajanı çalışmıyor (data/.strata_agent_token yok) — "
                          "ana makinede scripts\\start_strata_agent.bat çalıştırın.")
    return {"X-Strata-Token": token}


async def _agent(method: str, path: str, *, timeout: float, **kw) -> dict:
    try:
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.request(method, f"{config.STRATA_AGENT_URL}{path}",
                                headers=_agent_headers(), **kw)
    except httpx.ConnectError:
        raise StrataError("Strata ajanına bağlanılamadı (127.0.0.1:11436) — "
                          "ana makinede scripts\\start_strata_agent.bat çalıştırın.")
    try:
        data = r.json()
    except Exception:
        data = {"ok": False, "error": r.text[:300]}
    if r.status_code == 401:
        raise StrataError("Strata ajanı token'ı reddetti (data/.strata_agent_token).")
    return data


async def state(model: str, timeout: float = 2.0) -> str:
    """"down" (sunucu kapali) | "unloaded" (sunucu acik, model bosaltilmis) | "loaded"."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=1.0)) as c:
            r = await c.get(f"{base_url(model)}/v1/models", headers=headers(model))
        if r.status_code != 200:
            return "down"
        data = r.json().get("data") or []
        if not data:
            return "unloaded"
        st = ((data[0].get("status") or {}).get("value")) or "loaded"
        return "unloaded" if st == "unloaded" else "loaded"
    except Exception:
        return "down"


async def is_up(model: str, timeout: float = 2.0) -> bool:
    """Sunucu acik mi (model yuklu olmasa da)."""
    return await state(model, timeout) != "down"


async def is_loaded(model: str, timeout: float = 2.0) -> bool:
    return await state(model, timeout) == "loaded"


async def running() -> list[str]:
    """Modeli bellekte (RAM/VRAM) YUKLU olan Strata sunuculari."""
    names = models()
    sts = await asyncio.gather(*(state(n) for n in names))
    return [n for n, s in zip(names, sts) if s == "loaded"]


async def _control(model: str, path: str, timeout: float) -> httpx.Response:
    # Strata /load ve /unload yalniz JSON govdeli ve yabanci Origin'siz istekleri kabul eder.
    async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=5.0)) as c:
        return await c.post(f"{base_url(model)}{path}", json={},
                            headers={**headers(model), "Content-Type": "application/json"})


async def unload(model: str) -> None:
    """Modeli bosaltir (RAM + VRAM birakilir); sunucu acik kalir, sonraki yukleme ~25 sn."""
    if await state(model) != "loaded":
        return
    log.info("Strata modeli bosaltiliyor: %s", model)
    try:
        r = await _control(model, "/unload?wait=60", timeout=90)
        st = (r.json() or {}).get("status") if r.status_code in (200, 409) else None
    except Exception as e:
        st = f"hata: {e}"
    if st in ("unloaded", "not loaded"):
        return
    if await is_loaded(model):
        raise StrataError(f"Strata modeli boşaltılamadı ({model}): {st or r.text[:200]}")


async def unload_all(except_: str | None = None) -> None:
    for name in await running():
        if except_ and _key(name) == _key(except_):
            continue
        await unload(name)


async def stop(model: str) -> None:
    """Sunucuyu tamamen kapatir (ajan uzerinden). Normal gecislerde unload yeterlidir."""
    if not await is_up(model):
        return
    log.info("Strata durduruluyor: %s", model)
    data = await _agent("POST", "/stop", json={"profile": spec(model)["profile"]}, timeout=180)
    if not data.get("ok") and await is_up(model):
        raise StrataError(f"Strata durdurulamadı ({model}): {data.get('error') or data.get('state')}")


def _lock() -> asyncio.Lock:
    global _ensure_lock
    if _ensure_lock is None:
        _ensure_lock = asyncio.Lock()
    return _ensure_lock


async def _load(model: str) -> None:
    """Acik sunucuda modeli yukler (POST /load). Motor baslarken 503 donerse bekleyip yeniden dener."""
    deadline = time.monotonic() + config.STRATA_START_TIMEOUT
    while True:
        try:
            r = await _control(model, "/load", timeout=config.STRATA_START_TIMEOUT)
        except httpx.ConnectError:
            raise StrataError(f"Strata'ya bağlanılamadı ({base_url(model)})")
        except httpx.TimeoutException:
            raise StrataError(f"Strata modeli {config.STRATA_START_TIMEOUT:.0f} sn içinde yüklenemedi ({model})")
        if r.status_code == 200:
            return
        if r.status_code == 503 and time.monotonic() < deadline:
            try:
                wait = float(r.headers.get("Retry-After") or 3)
            except ValueError:
                wait = 3.0
            await asyncio.sleep(min(max(wait, 1.0), 15.0))
            continue
        try:
            msg = (r.json().get("error") or {}).get("message") or r.text
        except Exception:
            msg = r.text
        raise StrataError(f"Strata modeli yüklenemedi ({model}): {msg[:300]}")


async def ensure_loaded(model: str) -> None:
    """Modeli kullanima hazirlar: diger Strata modelini bosaltir; sunucu aciksa modeli
    yukler (/load), kapaliysa ajan uzerinden baslatir (baslatma modeli de yukler)."""
    async with _lock():
        st = await state(model)
        if st == "loaded":
            _start_watchdog()
            return
        await unload_all(except_=model)
        t0 = time.monotonic()
        if st == "unloaded":
            log.info("Strata modeli yukleniyor: %s", model)
            await _load(model)
        else:
            log.info("Strata baslatiliyor: %s (%s)", model, spec(model)["profile"])
            data = await _agent("POST", "/start", json={"profile": spec(model)["profile"]},
                                timeout=config.STRATA_START_TIMEOUT + 90)
            if not data.get("ok"):
                raise StrataError(f"Strata başlatılamadı ({model}): "
                                  f"{data.get('error') or data.get('state') or data}")
        deadline = time.monotonic() + 60
        while await state(model) != "loaded":
            if time.monotonic() > deadline:
                raise StrataError(f"Strata hazır değil: {base_url(model)} modeli yüklü göstermiyor.")
            await asyncio.sleep(1.0)
        log.info("Strata hazir: %s (%.0f sn)", model, time.monotonic() - t0)
        touch()
        _start_watchdog()


def touch() -> None:
    global _last_used
    _last_used = time.monotonic()


def start_idle_watch() -> None:
    """Uygulama acilisi: sayaci simdiden baslatir (Strata aciksa STRATA_IDLE_STOP_S sonra durur)."""
    if not config.STRATA_ENABLED:
        return
    touch()
    _start_watchdog()


def _start_watchdog() -> None:
    global _watchdog
    if config.STRATA_IDLE_STOP_S <= 0:
        return
    if _watchdog is None or _watchdog.done():
        _watchdog = asyncio.get_running_loop().create_task(_idle_loop())


async def _idle_loop() -> None:
    from . import model_gate
    while True:
        await asyncio.sleep(60)
        try:
            if model_gate.strata_busy():
                continue
            if time.monotonic() - _last_used < config.STRATA_IDLE_STOP_S:
                continue
            async with _lock():               # ensure_loaded ile yarismasin
                if model_gate.strata_busy():  # kontrol sirasinda yeni talep geldiyse
                    continue
                up = await running()
                if not up:
                    return
                log.info("Strata %.0f dk kullanilmadi; model bosaltiliyor (sunucu acik kalir): %s",
                         config.STRATA_IDLE_STOP_S / 60, up)
                await unload_all()
            return
        except Exception:
            log.warning("Strata bosta-bosaltma kontrolu basarisiz", exc_info=True)


# ── Ollama /api/chat <-> OpenAI /v1/chat/completions ─────────────────────────

def _to_openai_messages(messages: list[dict]) -> list[dict]:
    out: list[dict] = []
    pending_ids: list[str] = []          # sirayla role:"tool" mesajlarina verilecek id'ler
    n = 0
    for m in messages:
        role = m.get("role", "user")
        content = m.get("content") or ""
        if role == "tool":
            tid = pending_ids.pop(0) if pending_ids else f"call_{n}"
            n += 1
            out.append({"role": "tool", "tool_call_id": tid, "content": content})
            continue
        msg: dict = {"role": role}
        imgs = m.get("images") or []
        if imgs:
            parts = [{"type": "text", "text": content}] if content else []
            for b64 in imgs:
                url = b64 if str(b64).startswith("data:") else f"data:image/png;base64,{b64}"
                parts.append({"type": "image_url", "image_url": {"url": url}})
            msg["content"] = parts
        else:
            msg["content"] = content
        tcs = m.get("tool_calls") or []
        if role == "assistant" and tcs:
            pending_ids = []
            conv = []
            for tc in tcs:
                fn = tc.get("function") or {}
                args = fn.get("arguments")
                if not isinstance(args, str):
                    args = json.dumps(args or {}, ensure_ascii=False)
                tid = tc.get("id") or f"call_{n}"
                n += 1
                pending_ids.append(tid)
                conv.append({"id": tid, "type": "function",
                             "function": {"name": fn.get("name", ""), "arguments": args}})
            msg["tool_calls"] = conv
        out.append(msg)
    return out


def to_openai_payload(payload: dict, stream: bool) -> dict:
    opts = payload.get("options") or {}
    req: dict = {
        "model": _key(payload["model"]),
        "messages": _to_openai_messages(payload.get("messages") or []),
        "stream": stream,
    }
    if stream:
        req["stream_options"] = {"include_usage": True}
    if opts.get("temperature") is not None:
        req["temperature"] = opts["temperature"]
    if opts.get("top_p") is not None:
        req["top_p"] = opts["top_p"]
    if opts.get("num_predict") and opts["num_predict"] > 0:
        req["max_tokens"] = opts["num_predict"]
    if opts.get("stop"):
        req["stop"] = opts["stop"]
    if payload.get("tools"):
        req["tools"] = payload["tools"]
    think = payload.get("think")
    if think is not None:
        req["chat_template_kwargs"] = {"enable_thinking": bool(think)}
    return req


def _tool_calls_to_ollama(acc: dict[int, dict]) -> list[dict]:
    out = []
    for i in sorted(acc):
        tc = acc[i]
        raw = tc.get("arguments") or ""
        try:
            args = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            args = {"_raw": raw}
        out.append({"id": tc.get("id"), "function": {"name": tc.get("name", ""), "arguments": args}})
    return out


def _ns(ms) -> int:
    try:
        return int(float(ms) * 1_000_000)
    except Exception:
        return 0


async def chat_stream(client: httpx.AsyncClient, payload: dict) -> AsyncGenerator[dict, None]:
    """Ollama /api/chat (stream) karsiligi: Strata SSE akisini Ollama chunk'larina cevirir."""
    model = payload["model"]
    req = to_openai_payload(payload, stream=True)
    acc: dict[int, dict] = {}
    usage: dict = {}
    timings: dict = {}
    try:
        async with client.stream("POST", f"{base_url(model)}/v1/chat/completions",
                                 json=req, headers=headers(model)) as resp:
            if resp.status_code != 200:
                body = (await resp.aread()).decode("utf-8", "replace")
                yield {"error": f"Strata {resp.status_code}: {body[:300]}"}
                return
            async for line in resp.aiter_lines():
                line = line.strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    ch = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if ch.get("error"):
                    err = ch["error"]
                    yield {"error": err.get("message") if isinstance(err, dict) else str(err)}
                    return
                if ch.get("usage"):
                    usage = ch["usage"]
                if ch.get("timings"):
                    timings = ch["timings"]
                for choice in ch.get("choices") or []:
                    d = choice.get("delta") or {}
                    msg: dict = {}
                    rc = d.get("reasoning_content") or d.get("reasoning")
                    if rc:
                        msg["thinking"] = rc
                    if d.get("content"):
                        msg["content"] = d["content"]
                    for tc in d.get("tool_calls") or []:
                        slot = acc.setdefault(int(tc.get("index", len(acc))), {})
                        if tc.get("id"):
                            slot["id"] = tc["id"]
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            slot["name"] = slot.get("name", "") + fn["name"]
                        if fn.get("arguments"):
                            slot["arguments"] = slot.get("arguments", "") + fn["arguments"]
                    if msg:
                        yield {"message": {"role": "assistant", **msg}, "done": False}
    except httpx.ConnectError:
        raise StrataError(f"Strata'ya bağlanılamadı ({base_url(model)})")
    finally:
        touch()
    final: dict = {"role": "assistant", "content": ""}
    if acc:
        final["tool_calls"] = _tool_calls_to_ollama(acc)
    yield {"message": final, "done": True,
           "prompt_eval_count": usage.get("prompt_tokens", 0),
           "eval_count": usage.get("completion_tokens", 0),
           "eval_duration": _ns(timings.get("predicted_ms"))}


async def chat(client: httpx.AsyncClient, payload: dict) -> dict:
    """Ollama /api/chat (stream:false) karsiligi."""
    model = payload["model"]
    req = to_openai_payload(payload, stream=False)
    try:
        r = await client.post(f"{base_url(model)}/v1/chat/completions", json=req, headers=headers(model))
    except httpx.ConnectError:
        raise StrataError(f"Strata'ya bağlanılamadı ({base_url(model)})")
    finally:
        touch()
    if r.status_code != 200:
        raise StrataError(f"Strata {r.status_code}: {r.text[:300]}")
    data = r.json()
    m = ((data.get("choices") or [{}])[0].get("message")) or {}
    msg: dict = {"role": "assistant", "content": m.get("content") or ""}
    if m.get("reasoning_content"):
        msg["thinking"] = m["reasoning_content"]
    if m.get("tool_calls"):
        acc = {i: {"id": tc.get("id"), "name": (tc.get("function") or {}).get("name", ""),
                   "arguments": (tc.get("function") or {}).get("arguments") or ""}
               for i, tc in enumerate(m["tool_calls"])}
        msg["tool_calls"] = _tool_calls_to_ollama(acc)
    usage = data.get("usage") or {}
    return {"model": model, "message": msg, "done": True,
            "prompt_eval_count": usage.get("prompt_tokens", 0),
            "eval_count": usage.get("completion_tokens", 0),
            "eval_duration": _ns((data.get("timings") or {}).get("predicted_ms"))}


async def status() -> list[dict]:
    """Admin/sistem gorunumu icin: [{name, title, state, up, loaded}]."""
    names = models()
    sts = await asyncio.gather(*(state(n) for n in names))
    return [{"name": n, "title": config.STRATA_MODELS[n].get("title", n), "state": s,
             "up": s != "down", "loaded": s == "loaded",
             "profile": config.STRATA_MODELS[n].get("profile")}
            for n, s in zip(names, sts)]
