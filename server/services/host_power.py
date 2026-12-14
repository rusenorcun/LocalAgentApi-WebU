"""Ana makine (LLM bilgisayari) guc yonetimi: Wake-on-LAN ile uyandirma, bosta kapatma.

Akis:
  * LLM gerektiren bir istek gelir (HostPowerMiddleware) -> ensure_awake():
      - Ollama yanit veriyorsa makine aciktir: her zamanki gibi devam edilir.
      - Yanit vermiyorsa sihirli paket gonderilir (host agindaki wol-relay servisi
        uzerinden + dogrudan) ve Ollama ayaga kalkana kadar beklenir. Makine bu yolla
        acildiysa "woken_by_wol" isaretlenir (data/wol/durum.json; yeniden baslatmada korunur).
  * Izleyici (30 sn'de bir): makine WoL ile acildiysa ve WOL_IDLE_SHUTDOWN_S boyunca hicbir
    istek / GPU isi / arka plan uretimi olmadiysa ana makinedeki strata_agent'a
    POST /power/shutdown gonderilir. Ajan WOL_SHUTDOWN_DELAY_S geri sayar: makine o an
    kullaniliyorsa ekranda iptal edilebilir bir bildirim cikar, kullanilmiyorsa sessizce kapanir.
  * Geri sayim sirasinda yeni istek gelirse kapatma iptal edilir (POST /power/cancel).
    Kullanici bildirimden iptal ederse makine "kullaniciya gecmis" sayilir; isaret
    kaldirilir ve bir daha otomatik kapatilmaz (bir sonraki WoL uyandirmasina kadar).
  * Makine zaten acikken gelen isteklerde isaret konmaz: o makine hic otomatik kapatilmaz.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import socket
import time

import httpx

from .. import config

log = logging.getLogger(__name__)

WATCH_INTERVAL_S = 30.0
_UP_CACHE_S = 15.0                    # "ayakta" sonucunun gecerli kaldigi sure
_RESEND_S = 20.0                      # uyanma beklerken paketi tekrar gonderme araligi
_AGENT_RETRY_S = 300.0                # kapatma istegi basarisizsa tekrar deneme

_state: dict = {"woken_by_wol": False, "woken_at": None}
_loaded = False
_inflight = 0
_last_activity = time.time()
_up_until = 0.0                       # monotonic: bu ana kadar "ayakta" kabul et
_pending: dict | None = None          # ajana iletilmis kapatma istegi
_wake_lock: asyncio.Lock | None = None
_watch_task: asyncio.Task | None = None


class HostAsleep(Exception):
    """Ana makine zamaninda uyanmadi."""


# ── Durum dosyasi ────────────────────────────────────────────────────────────

def _state_file():
    return config.WOL_RELAY_DIR / "durum.json"


def _load() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    try:
        data = json.loads(_state_file().read_text(encoding="utf-8"))
        _state["woken_by_wol"] = bool(data.get("woken_by_wol"))
        _state["woken_at"] = data.get("woken_at")
    except Exception:
        pass


def _save() -> None:
    try:
        config.WOL_RELAY_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _state_file().with_suffix(".tmp")
        tmp.write_text(json.dumps(_state), encoding="utf-8")
        tmp.replace(_state_file())
    except Exception:
        log.warning("WoL durum dosyasi yazilamadi", exc_info=True)


def _set_woken(value: bool) -> None:
    _load()
    _state["woken_by_wol"] = value
    _state["woken_at"] = time.time() if value else None
    _save()


def _touch() -> None:
    global _last_activity
    _last_activity = time.time()


# ── Uyandirma ────────────────────────────────────────────────────────────────

_MAC_RE = re.compile(r"^[0-9A-Fa-f]{2}([-:]?[0-9A-Fa-f]{2}){5}$")


def magic_packet(mac: str) -> bytes:
    if not _MAC_RE.match(mac or ""):
        raise ValueError(f"gecersiz MAC: {mac!r}")
    raw = bytes.fromhex(re.sub(r"[-:]", "", mac))
    return b"\xff" * 6 + raw * 16


def _send_direct(mac: str) -> None:
    pkt = magic_packet(mac)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for addr in config.WOL_BROADCAST:
            try:
                s.sendto(pkt, (addr, config.WOL_PORT))
            except OSError:
                pass


def _request_relay(mac: str) -> None:
    """Host agindaki wol-relay servisi (scripts/wol_relay.py) bu dosyayi izler."""
    config.WOL_RELAY_DIR.mkdir(parents=True, exist_ok=True)
    f = config.WOL_RELAY_DIR / "uyandir.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"mac": mac, "ts": time.time()}), encoding="utf-8")
    tmp.replace(f)


def send_wake() -> None:
    mac = config.WOL_MAC
    magic_packet(mac)                          # MAC'i dogrula (gecersizse hata)
    try:
        _request_relay(mac)
    except Exception:
        log.warning("WoL relay istegi yazilamadi", exc_info=True)
    try:
        _send_direct(mac)
    except Exception:
        log.debug("Dogrudan WoL gonderimi basarisiz", exc_info=True)


async def is_up(timeout: float = 2.0) -> bool:
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=timeout)) as c:
            r = await c.get(config.WOL_CHECK_URL)
        return r.status_code < 500
    except Exception:
        return False


async def ensure_awake() -> None:
    """Makine aciksa hemen doner; kapaliysa uyandirip Ollama'yi bekler (HostAsleep)."""
    global _up_until, _wake_lock
    if not config.WOL_ENABLED:
        return
    if time.monotonic() < _up_until:
        return
    if await is_up():
        _up_until = time.monotonic() + _UP_CACHE_S
        return
    if _wake_lock is None:
        _wake_lock = asyncio.Lock()
    async with _wake_lock:
        if time.monotonic() < _up_until or await is_up():
            _up_until = time.monotonic() + _UP_CACHE_S
            return
        log.info("Ana makine kapali; Wake-on-LAN gonderiliyor (%s)", config.WOL_MAC)
        t0 = time.monotonic()
        deadline = t0 + config.WOL_WAKE_TIMEOUT_S
        next_send = t0
        while time.monotonic() < deadline:
            if time.monotonic() >= next_send:
                try:
                    send_wake()
                except ValueError as e:
                    raise HostAsleep(f"WOL_MAC ayarı hatalı: {e}") from None
                next_send = time.monotonic() + _RESEND_S
            await asyncio.sleep(3.0)
            if await is_up():
                log.info("Ana makine %.0f sn'de uyandi", time.monotonic() - t0)
                _set_woken(True)
                _touch()
                _up_until = time.monotonic() + _UP_CACHE_S
                return
        raise HostAsleep(f"Ana makine {config.WOL_WAKE_TIMEOUT_S:.0f} sn içinde uyanmadı.")


def waking() -> bool:
    """Su an bir uyandirma suruyor mu?"""
    return _wake_lock is not None and _wake_lock.locked()


async def needs_wake() -> bool:
    """Ana makine uyandirilmali mi? (WoL kapaliysa / makine ayaktaysa False; hizli kontrol)"""
    global _up_until
    if not config.WOL_ENABLED:
        return False
    if time.monotonic() < _up_until:
        return False
    if waking():
        return True
    if await is_up():
        _up_until = time.monotonic() + _UP_CACHE_S
        return False
    return True


async def _agent_up(timeout: float = 2.0) -> bool:
    """strata_agent ayakta mi (herhangi bir HTTP yaniti yeterli)."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=timeout)) as c:
            await c.get(f"{config.STRATA_AGENT_URL}/power/status")
        return True
    except Exception:
        return False


AGENT_WAIT_S = 90.0                   # uyanistan sonra Strata ajanini bekleme ust siniri

WAKE_MESSAGE = "Ana makine uyandırılıyor, lütfen bekleyin..."


async def wake_for_stream(emit, model: str | None = None) -> bool:
    """Akisli sohbet uclari icin uyandirma.

    Makine ayaktaysa hicbir sey yapmaz (False). Kapaliysa once
    emit({"type": "wake", "state": "waking", ...}) ile arayuze haber verir, makineyi
    uyandirir (Ollama yanit verene kadar; Strata modeliyse ajan da ayaga kalkana kadar)
    ve emit({"type": "wake", "state": "ready"}) gonderir (True). Uyanmazsa HostAsleep.
    """
    if not await needs_wake():
        return False
    await emit({"type": "wake", "state": "waking", "message": WAKE_MESSAGE})
    await ensure_awake()
    try:
        from . import strata
        if model and strata.is_strata(model):
            deadline = time.monotonic() + AGENT_WAIT_S
            while not await _agent_up() and time.monotonic() < deadline:
                await asyncio.sleep(2.0)
    except Exception:
        log.debug("Strata ajani beklenirken hata", exc_info=True)
    await emit({"type": "wake", "state": "ready"})
    return True


# ── Etkinlik takibi ──────────────────────────────────────────────────────────

async def begin(wake: bool = True) -> None:
    """LLM istegi basladi: varsa kapatmayi iptal et, makineyi uyandir.

    wake=False: yalniz etkinlik takibi (uyandirmayi akis kendisi yapar; wake_for_stream).
    """
    global _inflight
    _inflight += 1
    _touch()
    try:
        if _pending is not None:
            await _cancel_shutdown("yeni istek")
        if wake:
            await ensure_awake()
    except BaseException:
        _inflight -= 1
        raise


def end() -> None:
    global _inflight
    _inflight = max(0, _inflight - 1)
    _touch()


def busy() -> bool:
    if _inflight > 0:
        return True
    try:
        from . import live_state, model_gate
        st = model_gate.stats()
        if st["busy"] or st["waiting"]:
            return True
        if live_state.active_chat_ids():
            return True
    except Exception:
        log.debug("busy kontrolu", exc_info=True)
    return False


# ── Ana makinedeki ajan (scripts/strata_agent.py, /power/*) ──────────────────

async def _agent(method: str, path: str, **kw) -> dict | None:
    try:
        token = config.STRATA_TOKEN_FILE.read_text(encoding="utf-8").strip()
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=3.0)) as c:
            r = await c.request(method, f"{config.STRATA_AGENT_URL}{path}",
                                headers={"X-Strata-Token": token}, **kw)
        if r.status_code != 200:
            log.warning("Guc ajani %s %s -> HTTP %s: %s", method, path, r.status_code, r.text[:200])
            return None
        return r.json()
    except Exception as e:
        log.debug("Guc ajani %s %s: %s", method, path, e)
        return None


async def _cancel_shutdown(reason: str) -> None:
    global _pending
    _pending = None
    res = await _agent("POST", "/power/cancel", json={"reason": reason})
    log.info("Ana makine kapatmasi iptal edildi (%s): %s", reason, "ok" if res else "ajan yanit vermedi")


async def _request_shutdown() -> bool:
    global _pending
    res = await _agent("POST", "/power/shutdown", json={"delay_s": config.WOL_SHUTDOWN_DELAY_S})
    if not res or not res.get("ok"):
        return False
    _pending = {"at": time.time()}
    log.info("Ana makine %.0f dk bostaydi; kapatma istendi (%s sn geri sayim, bildirim: %s)",
             (time.time() - _last_activity) / 60, config.WOL_SHUTDOWN_DELAY_S, res.get("notify"))
    return True


async def tick() -> None:
    """Izleyicinin bir adimi (testler dogrudan cagirir)."""
    global _pending, _last_activity, _up_until
    _load()
    if not config.WOL_ENABLED or not _state["woken_by_wol"]:
        _pending = None
        return
    if busy():
        _touch()
        if _pending is not None:
            await _cancel_shutdown("is suruyor")
        return
    if _pending is not None:
        st = await _agent("GET", "/power/status")
        if st is None:
            if not await is_up():
                log.info("Ana makine kapandi")
                _pending = None
                _up_until = 0.0
                _set_woken(False)
            return
        state = st.get("state")
        if state == "cancelled":
            _pending = None
            if st.get("reason") == "user":
                log.info("Kapatma ana makinede kullanici tarafindan iptal edildi; "
                         "makine artik otomatik kapatilmayacak")
                _set_woken(False)
            else:
                _touch()
        elif state in ("idle", "error"):  # ajan yeniden basladi / kapatma komutu basarisiz
            if state == "error":
                log.warning("Ana makine kapatilamadi: %s", st.get("error"))
            _pending = None
            _touch()
        return
    if time.time() - _last_activity < config.WOL_IDLE_SHUTDOWN_S:
        return
    if not await is_up():                 # elle kapatilmis
        _up_until = 0.0
        _set_woken(False)
        return
    if not await _request_shutdown():
        log.warning("Guc ajanina ulasilamadi; kapatma %.0f sn sonra tekrar denenecek", _AGENT_RETRY_S)
        _last_activity = time.time() - config.WOL_IDLE_SHUTDOWN_S + _AGENT_RETRY_S


async def _watch() -> None:
    while True:
        try:
            await tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("Guc izleyicisi hatasi", exc_info=True)
        await asyncio.sleep(WATCH_INTERVAL_S)


def start() -> None:
    global _watch_task
    _load()
    if not config.WOL_ENABLED or (_watch_task and not _watch_task.done()):
        return
    _watch_task = asyncio.get_running_loop().create_task(_watch())


async def stop() -> None:
    global _watch_task
    if _watch_task:
        _watch_task.cancel()
        await asyncio.gather(_watch_task, return_exceptions=True)
        _watch_task = None


def stats() -> dict:
    _load()
    return {
        "enabled": config.WOL_ENABLED,
        "woken_by_wol": _state["woken_by_wol"],
        "woken_at": _state["woken_at"],
        "inflight": _inflight,
        "idle_s": round(time.time() - _last_activity),
        "shutdown_pending": _pending is not None,
        "waking": waking(),
    }


def _reset_for_tests() -> None:
    global _loaded, _inflight, _up_until, _pending, _wake_lock, _last_activity
    _state.update(woken_by_wol=False, woken_at=None)
    _loaded = True
    _inflight = 0
    _up_until = 0.0
    _pending = None
    _wake_lock = None
    _last_activity = time.time()


# ── ASGI ara katmani ─────────────────────────────────────────────────────────

# LLM/GPU kullanan uclar. Digerleri (sohbet listesi, ayarlar, giris...) makineyi uyandirmaz.
_ANY_METHOD = re.compile(r"^/(api/v2/openai/v1|v1|api/v2/ollama/proxy)(/|$)")
_WRITE_ONLY = re.compile(
    r"^/api/v2/("
    r"chats/[^/]+/(messages|regenerate|compact|upload|inject-document)"
    r"|chats/batch-summarize"
    r"|images(/.*)?|translate(/.*)?|rag(/.*)?|summaries(/.*)?|models(/.*)?"
    r")$")


# Uyandirmayi SSE akisi icinde kendisi yapan uclar ("uyandiriliyor" durumunu gosterebilsin).
_STREAM_WAKE = re.compile(r"^/api/v2/chats/[^/]+/(messages|regenerate)$")


def wakes_in_stream(method: str, path: str) -> bool:
    return method == "POST" and bool(_STREAM_WAKE.match(path))


def wants_host(method: str, path: str) -> bool:
    if _ANY_METHOD.match(path):
        return method != "OPTIONS"
    return method not in ("GET", "HEAD", "OPTIONS") and bool(_WRITE_ONLY.match(path))


class HostPowerMiddleware:
    """LLM isteklerinden once makineyi uyandirir; istek (akis dahil) bitene kadar mesgul sayar.

    Sohbet mesaj/yeniden-uret akislarinda yalniz etkinligi sayar: uyandirma akisin
    icinde yapilir (wake_for_stream) ki arayuz "uyandiriliyor" durumunu gosterebilsin.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or not config.WOL_ENABLED
                or not wants_host(scope.get("method", "GET"), scope.get("path", ""))):
            return await self.app(scope, receive, send)
        method, path = scope.get("method", "GET"), scope.get("path", "")
        try:
            await begin(wake=not wakes_in_stream(method, path))
        except HostAsleep as e:
            body = json.dumps({"detail": str(e)}, ensure_ascii=False).encode("utf-8")
            await send({"type": "http.response.start", "status": 503,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"retry-after", b"60"),
                                    (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        try:
            await self.app(scope, receive, send)
        finally:
            end()
