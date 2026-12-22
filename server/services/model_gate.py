"""Buyuk model sirasi (tek GPU + sistem RAM'i tasmasin) — model-benzesimli kapi.

Kapi, tek bir FIFO bekleme listesi ve "aktif talepler" kumesiyle calisir.
Talep turleri: model(ad) = buyuk, yerel Ollama modeli; image = ComfyUI isi.

Verme kurali: yeni talep yalniz (1) onunde bekleyen yoksa ve (2) aktif taleplerle
uyumluysa hemen verilir; degilse listenin sonuna girer. Uyumluluk: ayni buyuk
model = uyumlu (birlikte calisir); farkli buyuk model ya da image = uyumsuz.
Bir talep birakilinca liste bastan taranir, uyumlu oldugu surece sirayla verilir.

Yeni bir "donem" baslarken (aktif talep yokken) donemin lideri bellekteki BOSTAKI
diger buyuk modelleri bosaltir (keep_alive=0) ve /api/ps'ten dustukleri gorulene
kadar bekler; ayni doneme katilan talepler bu adimin bitmesini bekler.

Talepsiz gecenler: KUCUK modeller (boyut < BIG_MODEL_MIN_GB; orn. bge-m3, 7B
yardimcilar), uzak Ollama baglantilari (baska makinenin GPU'su) ve
SEQUENTIAL_MODEL_LOADING kapaliyken model talepleri. Gorsel talebi her zaman uygulanir
(16 GB'ta Ollama'nin buyuk modeli ile ComfyUI birlikte sigmaz).

API baglantilari (/v1, Ollama proxy, MCP): ayni kapidan gecer ama bekleme suresi
config.GATE_QUEUE_TIMEOUT_S ile sinirlidir (GateTimeout). keep_alive en fazla
config.API_KEEP_ALIVE olur. API'de istegi suren modeller (stats()["api_models"]) istek
ortasinda bosaltilmaz: lider, istekleri bitene kadar bekler, sonra bosaltir.

Ust uste binme yok: lider, bosaltilan modeller /api/ps'ten dusene kadar yeni modeli
yuklemez. MODEL_UNLOAD_TIMEOUT asilinca uyari yazar ve bosaltma istegini yineler;
MODEL_UNLOAD_MAX_WAIT asilinca talep UnloadTimeout ile reddedilir (ayni donemin diger
talepleri de). Boylece eski model bellekteyken yenisi asla yuklenmeye baslamaz.

Strata modelleri ("strata/<ad>", services/strata.py): her zaman buyuk model talebidir
(SEQUENTIAL_MODEL_LOADING kapali olsa bile — Strata ile Ollama'nin buyuk modeli ayni
16 GB VRAM'e sigmaz). Strata doneminin lideri Ollama'daki TUM buyuk modelleri bosaltir
(Ollama bostaki modeli kendiliginden birakmaz), sonra Strata modelini yukler. Ollama buyuk
modeli / gorsel doneminin lideri ise once Strata modelini bosaltir (sunucu acik kalir).
"""
import asyncio
import logging
import re
import time
from collections import Counter, deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import httpx

from .. import config
from . import strata

log = logging.getLogger(__name__)

_api_active: Counter = Counter()     # API'de aktif modeller (normalize ad -> istek sayisi)

_RESEND_UNLOAD_S = 5.0               # bosalmayan modele bosaltma istegini yineleme alt siniri

_sizes: dict[str, int] = {}          # /api/tags boyut onbellegi (normalize ad -> bayt)
_sizes_at = 0.0
_SIZES_TTL = 300.0


def _norm(name: str | None) -> str:
    """Etiketsiz adlari Ollama'nin /api/ps bicimine getirir (bge-m3 -> bge-m3:latest)."""
    name = (name or "").strip()
    if name and ":" not in name.rsplit("/", 1)[-1]:
        name += ":latest"
    return name


# -- Kapi durumu --------------------------------------------------------------

class GateTimeout(Exception):
    """Sirada beklerken zaman asimi (API/MCP istekleri)."""


class UnloadTimeout(GateTimeout):
    """Onceki buyuk model MODEL_UNLOAD_MAX_WAIT icinde bellekten cikmadi."""


@dataclass(eq=False)
class _Claim:
    kind: str                        # "model" | "image"
    model: str                       # normalize ad ("" = image)
    keep: str | None = None
    since: float = field(default_factory=time.monotonic)


@dataclass(eq=False)
class _Period:
    ready: asyncio.Event = field(default_factory=asyncio.Event)
    error: "BaseException | None" = None      # lider hazirlikta basarisiz oldu


@dataclass(eq=False)
class _Waiter:
    claim: _Claim
    fut: asyncio.Future
    enqueued: float = field(default_factory=time.monotonic)
    granted: bool = False
    leader: bool = False
    period: "_Period | None" = None


_active: list[_Claim] = []
_waiters: deque[_Waiter] = deque()
_period: "_Period | None" = None


def _reset_for_tests() -> None:
    global _period
    _active.clear()
    _waiters.clear()
    _api_active.clear()
    _period = None


def _compatible(claim: _Claim) -> bool:
    return all(a.kind == "model" and claim.kind == "model" and a.model == claim.model
               for a in _active)


def _dispatch() -> None:
    """Bekleme listesini bastan tarar; uyumlu oldugu surece talepleri verir (FIFO)."""
    global _period
    while _waiters:
        w = _waiters[0]
        if w.fut.done():                      # iptal / zaman asimi: listeden dus
            _waiters.popleft()
            continue
        if not _compatible(w.claim):
            return
        _waiters.popleft()
        w.leader = not _active                # aktif talep yoksa yeni donem baslar
        if w.leader:
            _period = _Period()
        w.period = _period
        _active.append(w.claim)
        w.granted = True
        w.fut.set_result(None)


def _remove_waiter(w: _Waiter) -> None:
    try:
        _waiters.remove(w)
    except ValueError:
        pass
    _dispatch()                               # bastaki kalktiysa arkadakiler ilerleyebilir


def _release_claim(claim: _Claim) -> None:
    global _period
    try:
        _active.remove(claim)
    except ValueError:
        return
    if claim.kind == "model" and strata.is_strata(claim.model):
        strata.touch()                        # bosta-durdurma sayaci buradan baslar
    if not _active:
        _period = None
    _dispatch()


class Lease:
    """Kapi talebi. release() tekrar cagrilabilir (idempotent)."""

    __slots__ = ("_claim", "_api_key", "_open")

    def __init__(self, claim: "_Claim | None", api_key: str = ""):
        self._claim = claim
        self._api_key = api_key
        self._open = claim is not None or bool(api_key)
        if api_key:
            _api_active[api_key] += 1

    def release(self) -> None:
        if not self._open:
            return
        self._open = False
        if self._api_key:
            _api_active[self._api_key] -= 1
            if _api_active[self._api_key] <= 0:
                del _api_active[self._api_key]
        if self._claim is not None:
            _release_claim(self._claim)


_DUR_PART = re.compile(r"(-?\d+(?:\.\d+)?)(ns|us|µs|ms|s|m|h)")
_DUR_UNIT = {"ns": 1e-9, "us": 1e-6, "µs": 1e-6, "ms": 1e-3, "s": 1.0, "m": 60.0, "h": 3600.0}


def _seconds(value) -> float | None:
    """Ollama keep_alive degerini saniyeye cevirir ("2m", "1h30m", 300, "-1")."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().replace(" ", "")
    try:
        return float(s)
    except ValueError:
        pass
    parts = _DUR_PART.findall(s)
    if not parts or "".join(a + b for a, b in parts) != s:
        return None
    return sum(float(a) * _DUR_UNIT[b] for a, b in parts)


def api_keep_alive(requested=None):
    """API istekleri icin keep_alive: istemci daha KISA istediyse o, degilse tavan.

    Suresiz ("-1"), tavandan uzun veya okunamayan degerler tavana cekilir.
    """
    cap = _seconds(config.API_KEEP_ALIVE)
    req = _seconds(requested)
    if cap is not None and req is not None and 0 <= req <= cap:
        return requested
    return config.API_KEEP_ALIVE


# ── Dahili buyuk model sirasi ─────────────────────────────────────────────────

async def _model_size(client: httpx.AsyncClient, name: str) -> int | None:
    global _sizes_at
    key = _norm(name)
    if key not in _sizes or time.monotonic() - _sizes_at > _SIZES_TTL:
        try:
            r = await client.get(f"{config.OLLAMA_HOST}/api/tags")
            r.raise_for_status()
            fresh = {}
            for m in r.json().get("models", []):
                n = m.get("name") or m.get("model")
                if n:
                    fresh[_norm(n)] = int(m.get("size") or 0)
            _sizes.clear()
            _sizes.update(fresh)
            _sizes_at = time.monotonic()
        except Exception:
            pass
    return _sizes.get(key)


def _is_big(size: int | None) -> bool:
    # Boyutu bilinmeyen model guvenli tarafta kalsin: buyuk say.
    return size is None or size >= config.BIG_MODEL_MIN_GB * 1e9


async def _loaded_models(client: httpx.AsyncClient) -> list[str] | None:
    try:
        r = await client.get(f"{config.OLLAMA_HOST}/api/ps")
        r.raise_for_status()
        return [n for m in r.json().get("models", []) if (n := m.get("name") or m.get("model"))]
    except Exception:
        return None


async def _unload(client: httpx.AsyncClient, name: str) -> None:
    body = {"model": name, "prompt": "", "keep_alive": 0, "stream": False}
    try:
        r = await client.post(f"{config.OLLAMA_HOST}/api/generate", json=body)
        if r.status_code != 200:
            # Yalniz-embedding modelleri generate'i reddedebilir
            await client.post(f"{config.OLLAMA_HOST}/api/embed", json={"model": name, "input": [], "keep_alive": 0})
    except Exception:
        log.warning("Model bosaltilamadi: %s", name, exc_info=True)


async def _evict_other_big(client: httpx.AsyncClient, model: str, keep: str | None,
                           all_models: bool = False) -> None:
    """Hedef disindaki buyuk modelleri bosaltir ve /api/ps'ten dusmelerini bekler.

    all_models=True: kucukler dahil TUM Ollama modellerini bosaltir (Strata icin:
    Strata'nin uzman onbellegi bos VRAM'e gore boyutlanir).
    API'de istegi suren model istek ortasinda bosaltilmaz; istek bitince bosaltilir.
    Modeller MODEL_UNLOAD_MAX_WAIT icinde cikmazsa UnloadTimeout (yeni model yuklenmez).
    """
    spare = {_norm(model), _norm(keep)}
    loaded = await _loaded_models(client)
    if not loaded:
        return
    victims = {}
    for n in loaded:
        k = _norm(n)
        if k in spare:
            continue
        if all_models or _is_big(await _model_size(client, n)):
            victims[k] = n
    if not victims:
        return
    log.info("Buyuk model sirasi: %s oncesi bosaltiliyor: %s", _norm(model) or "gorsel/strata",
             list(victims.values()))

    t0 = time.monotonic()
    warn_at = t0 + config.MODEL_UNLOAD_TIMEOUT
    deadline = t0 + max(config.MODEL_UNLOAD_MAX_WAIT, config.MODEL_UNLOAD_TIMEOUT)
    sent: dict[str, float] = {}                    # model -> son bosaltma istegi (monotonic)
    remaining = list(victims.values())
    warned = False
    while True:
        now = time.monotonic()
        for n in remaining:
            k = _norm(n)
            if k in _api_active:                  # istegi suruyor: bitmesini bekle
                continue
            # Ilk istek hemen; bosalmadiysa (orn. araya baska istek girdi) yinele
            if k not in sent or now - sent[k] >= max(config.MODEL_UNLOAD_TIMEOUT, _RESEND_UNLOAD_S):
                sent[k] = now
                await _unload(client, n)
        await asyncio.sleep(0.5)
        loaded = await _loaded_models(client)
        if loaded is None:
            return
        remaining = [n for n in loaded if _norm(n) in victims]
        if not remaining:
            return
        now = time.monotonic()
        if not warned and now >= warn_at:
            warned = True
            log.warning("Buyuk model sirasi: %s %.0f sn icinde bosalmadi; bekleniyor "
                        "(yeni model, eskisi cikmadan yuklenmeyecek)",
                        remaining, config.MODEL_UNLOAD_TIMEOUT)
        if now >= deadline:
            raise UnloadTimeout(
                f"Önceki model bellekten çıkmadı ({', '.join(remaining)}); "
                f"{_norm(model) or 'yeni iş'} {now - t0:.0f} sn sonra iptal edildi. "
                f"Biraz sonra tekrar deneyin.")


async def _is_big_model(model: str) -> bool:
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            return _is_big(await _model_size(client, model))
    except Exception:
        return True


async def _prepare(claim: _Claim) -> None:
    """Yeni donemin lideri: bellekte bostaki diger buyuk modelleri bosaltir.

    Strata talebi: Ollama'yi tamamen bosaltir, sonra Strata modelini yukler (hata yukari
    firlatilir — kullanici nedenini gorsun). Diger talepler: once Strata modeli bosaltilir.
    """
    if claim.kind == "model" and strata.is_strata(claim.model):
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                await _evict_other_big(client, "", None, all_models=True)
        except UnloadTimeout:
            raise
        except Exception:
            log.warning("Strata oncesi Ollama bosaltma basarisiz", exc_info=True)
        await strata.ensure_loaded(claim.model)
        return
    try:
        if config.STRATA_ENABLED:
            await strata.unload_all()
    except Exception:
        log.warning("Strata modeli bosaltilamadi; devam ediliyor", exc_info=True)
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            if claim.kind == "image":
                await _evict_other_big(client, "", None)
            else:
                await _evict_other_big(client, claim.model, claim.keep)
    except UnloadTimeout:
        raise
    except Exception:
        log.warning("Buyuk model sirasi kontrolu basarisiz", exc_info=True)


async def acquire(model: str | None, *, kind: str = "model", timeout: float | None = None,
                  keep: str | None = None, local: bool = True, api: bool = False) -> Lease:
    """Kapidan talep alir (gerekirse FIFO bekler). timeout=None: suresiz bekler.

    Talepsiz gecen durumlarda (kucuk model, uzak baglanti, kapi kapali) bos bir Lease doner;
    api=True ise model yine de "API'de aktif" sayilir (bosaltilmaz).
    """
    key = _norm(model) if kind == "model" else ""
    api_key = key if (api and kind == "model") else ""
    if kind == "model" and strata.is_strata(model):
        pass                                  # Strata: her zaman talep (baslat/durdur kapida)
    elif kind == "model":
        if not key or not local or not config.SEQUENTIAL_MODEL_LOADING:
            return Lease(None, api_key)
        if not await _is_big_model(model):
            return Lease(None, api_key)
    claim = _Claim(kind=kind, model=key, keep=_norm(keep) if keep else None)
    waiter = _Waiter(claim=claim, fut=asyncio.get_running_loop().create_future())
    _waiters.append(waiter)
    _dispatch()
    try:
        await asyncio.wait_for(waiter.fut, timeout)
        if waiter.leader:
            try:
                await _prepare(claim)
            except BaseException as e:
                waiter.period.error = e
                raise
            finally:
                waiter.period.ready.set()
        else:
            await waiter.period.ready.wait()
            err = waiter.period.error
            if isinstance(err, UnloadTimeout):
                # Lider eski modeli bosaltamadi: bu donemde yukleme yapilmaz
                raise UnloadTimeout(str(err))
            if isinstance(err, asyncio.CancelledError):
                # Lider hazirlik ortasinda iptal edildi: bosaltmayi bu talep tamamlasin
                await _prepare(claim)
            elif err is not None:
                # Lider hazirlikta dustu (orn. Strata yuklenemedi): ayni hatayi gor
                raise err
    except asyncio.TimeoutError:
        _remove_waiter(waiter)
        raise GateTimeout(f"{timeout:g} sn: {key or kind}") from None
    except BaseException:
        if waiter.granted:
            _release_claim(claim)
        else:
            _remove_waiter(waiter)
        raise
    return Lease(claim, api_key)


@asynccontextmanager
async def claim(model: str | None, *, kind: str = "model", timeout: float | None = None,
                keep: str | None = None, local: bool = True, api: bool = False):
    lease = await acquire(model, kind=kind, timeout=timeout, keep=keep, local=local, api=api)
    try:
        yield lease
    finally:
        lease.release()


async def acquire_ticks(model: str | None, *, local: bool = True, timeout: float | None = None,
                        tick: float | None = None):
    """API akislari icin: beklerken None (keepalive zamani), sonunda Lease yield eder.

    Zaman asiminda GateTimeout. Tuketici kapatirsa/iptal olursa bekleyen talep sirasindan cikar.
    """
    timeout = config.GATE_QUEUE_TIMEOUT_S if timeout is None else timeout
    tick = config.GATE_KEEPALIVE_S if tick is None else tick
    task = asyncio.ensure_future(acquire(model, local=local, timeout=timeout, api=True))
    delivered = False
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=tick)
            if done:
                lease = task.result()
                delivered = True
                yield lease
                return
            yield None
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        elif not delivered and not task.cancelled() and task.exception() is None:
            task.result().release()


@asynccontextmanager
async def api_use(model: str | None, *, local: bool = True, timeout: float | None = None):
    """API/MCP istegi: kapidan gecer, model istek suresince "API'de aktif" sayilir."""
    t = config.GATE_QUEUE_TIMEOUT_S if timeout is None else timeout
    async with claim(model, timeout=t, local=local, api=True):
        yield


@asynccontextmanager
async def internal(model: str | None, keep: str | None = None):
    """Dahili Ollama islemi. Buyuk modelse kapidan gecer (suresiz bekler); kucukse dogrudan calisir.

    keep: bosaltilmayacak orkestrator model (companion cagrilar icin).
    """
    if not config.SEQUENTIAL_MODEL_LOADING and not strata.is_strata(model):
        yield
        return
    async with claim(model or config.MODEL_NAME, keep=keep):
        yield


@asynccontextmanager
async def image():
    """ComfyUI gorsel isi: kapida tek basina calisir ve baska buyuk model aktif degilken
    Ollama'daki TUM buyuk modelleri bosaltir (VRAM ComfyUI'ya kalir).
    SEQUENTIAL_MODEL_LOADING kapali olsa bile uygulanir: 16 GB'ta ikisi sigmaz."""
    async with claim("", kind="image"):
        yield


@asynccontextmanager
async def video():
    """ComfyUI video isi: image() gibi, ama 'kucuk' sayilan Ollama modelleri de (sohbet modeli,
    prompt ureticisi) bosaltilir. LTX kartin tamamini kullanir; yaninda 1-2 GB'lik bir model
    kalmasi bile VAE cozumunu dakikalarca yavaslatir. Bosaltma en iyi cabadir: isi dusurmez."""
    async with image():
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                await _evict_other_big(client, "", None, all_models=True)
        except Exception:  # noqa: BLE001 - UnloadTimeout dahil: yavas da olsa uretim surebilir
            log.warning("Video oncesi Ollama bosaltma basarisiz", exc_info=True)
        yield


def strata_busy() -> bool:
    """Aktif ya da bekleyen bir Strata talebi var mi? (bosta-durdurma icin)"""
    return any(c.kind == "model" and strata.is_strata(c.model) for c in _active) or \
        any(not w.fut.done() and w.claim.kind == "model" and strata.is_strata(w.claim.model)
            for w in _waiters)


def stats() -> dict:
    now = time.monotonic()
    return {
        "busy": bool(_active),
        "api_models": dict(_api_active),
        "active": [{"kind": c.kind, "model": c.model, "since_s": round(now - c.since, 1)}
                   for c in _active],
        "waiting": [{"kind": w.claim.kind, "model": w.claim.model,
                     "waited_s": round(now - w.enqueued, 1)}
                    for w in _waiters if not w.fut.done()],
    }
