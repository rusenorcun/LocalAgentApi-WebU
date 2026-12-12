"""API v2 — Model kataloğu: listeleme (kullanıcı) + yönetim (admin)."""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import chat, config
from ..auth_v2 import current_user, require_admin
from ..database import ModelCatalog, User, get_session
from ..services.text_utils import sse as _sse

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v2/models", tags=["models"])


# ── Şemalar ───────────────────────────────────────────────────────────────────

class ModelUpdate(BaseModel):
    name_tr: str | None = Field(default=None, max_length=60)
    name_en: str | None = Field(default=None, max_length=60)
    desc_tr: str | None = Field(default=None, max_length=300)
    desc_en: str | None = Field(default=None, max_length=300)
    strengths: list[str] | None = None
    speed: int | None = Field(default=None, ge=1, le=5)
    enabled: bool | None = None
    is_default: bool | None = None
    internal: bool | None = None
    is_vision: bool | None = None
    # Model bazlı üretim ayarları: 0 gönderilirse temizlenir (global'e döner).
    # Manuel değer verilirse tune_auto otomatik kapanır.
    num_ctx: int | None = Field(default=None, ge=0, le=131072)
    num_gpu: int | None = Field(default=None, ge=0, le=256)
    tune_auto: bool | None = None


class ModelCreate(BaseModel):
    ollama_name: str = Field(min_length=1, max_length=120)
    name_tr: str = Field(default="", max_length=60)
    name_en: str = Field(default="", max_length=60)
    desc_tr: str = Field(default="", max_length=300)
    desc_en: str = Field(default="", max_length=300)
    strengths: list[str] = Field(default_factory=list)
    speed: int = Field(default=3, ge=1, le=5)
    enabled: bool = True
    internal: bool = False
    is_vision: bool = False
    is_default: bool = False


# ── Yardımcı ─────────────────────────────────────────────────────────────────

def _model_dict(m: ModelCatalog, lang: str = "tr", admin: bool = False) -> dict:
    name_i18n = json.loads(m.name_i18n_json or "{}")
    desc_i18n = json.loads(m.desc_i18n_json or "{}")
    strengths = json.loads(m.strengths_json or "[]")
    d = {
        "id": m.id,
        "display_name": name_i18n.get(lang) or name_i18n.get("tr") or m.ollama_name,
        "description": desc_i18n.get(lang) or desc_i18n.get("tr") or "",
        "strengths": strengths,
        "speed": m.speed,
        "is_default": m.is_default,
        "is_vision": m.is_vision,
        "enabled": m.enabled,
        # Seçim anahtarı olarak gerekli: chat.model bu ham adla saklanır,
        # UI eşleştirme ve model değiştirme bunsuz çalışamaz.
        "ollama_name": m.ollama_name,
    }
    if admin:
        d["internal"] = m.internal
        d["name_i18n"] = name_i18n
        d["desc_i18n"] = desc_i18n
        d["num_ctx"] = m.num_ctx
        d["num_gpu"] = m.num_gpu
        d["tune_auto"] = m.tune_auto
    return d


# ── Kullanıcı uçları ─────────────────────────────────────────────────────────

@router.get("")
async def list_models(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
    include_internal: bool = False,
):
    """Kullanıcıya gösterilen model listesi.
    Varsayılan: enabled=True, internal=False. include_internal=True ise dahili
    modeller de eklenir (caption/görsel seçici için — örn. Görü Mini)."""
    lang = user.lang_pref or "tr"
    conds = [ModelCatalog.enabled == True]  # noqa: E712
    if not include_internal:
        conds.append(ModelCatalog.internal == False)  # noqa: E712
    result = await db.execute(
        select(ModelCatalog)
        .where(*conds)
        .order_by(ModelCatalog.is_default.desc(), ModelCatalog.id)
    )
    catalog = result.scalars().all()

    # Katalogda yoksa Ollama'dan gelen ham modeller (adlandırılmamış olarak)
    if not catalog:
        ollama_models = await chat.list_models()
        return {
            "models": [{"id": None, "display_name": m["name"], "ollama_name": m["name"],
                        "description": "", "strengths": [], "speed": 3,
                        "is_default": m["name"] == config.MODEL_NAME, "enabled": True}
                       for m in ollama_models],
            "default": config.MODEL_NAME,
        }

    default_model = next((m.ollama_name for m in catalog if m.is_default), config.MODEL_NAME)
    return {
        "models": [_model_dict(m, lang) for m in catalog],
        "default": default_model,
    }


# ── Admin uçları ─────────────────────────────────────────────────────────────

@router.get("/admin")
async def admin_list_models(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """Admin: tüm modeller (internal dahil) + Ollama keşif listesi."""
    result = await db.execute(select(ModelCatalog).order_by(ModelCatalog.id))
    catalog = result.scalars().all()

    # Ollama'daki mevcut modeller
    ollama_raw = await chat.list_models()
    ollama_names = {m["name"] for m in ollama_raw}
    catalog_names = {m.ollama_name for m in catalog}

    # Sistem tarafindan referanslanan YARDIMCI modeller (ozetleme,
    # embedding...). Katalogda yoklar ama SILINIRSE ozellikler bozulur
    # — panelde ayrica isaretlenir.
    helper_names = {n for n in (
        config.MODEL_NAME, config.SUMMARY_MODEL, config.EMBED_MODEL,
    ) if n}
    _sizes = {m["name"]: m.get("size", 0) for m in ollama_raw}

    unnamed = [
        {
            "ollama_name": n,
            "display_name": None,
            "size": _sizes.get(n, 0),
            # Sistem yardimcisi mi? (silinirse ozellik bozulur)
            "helper": n in helper_names,
            # Kullanici sohbetlerinde secilebilir mi? (katalogda yok = hayir)
            "unused": n not in helper_names,
        }
        for n in sorted(ollama_names - catalog_names)
    ]

    return {
        "catalog": [_model_dict(m, "tr", admin=True) for m in catalog],
        "unnamed_ollama_models": unnamed,
    }


@router.post("/admin")
async def admin_create_model(
    body: ModelCreate,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    existing = await db.execute(
        select(ModelCatalog).where(ModelCatalog.ollama_name == body.ollama_name)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Model zaten katalogda")

    if body.is_default:
        from sqlalchemy import update as sqla_update
        await db.execute(sqla_update(ModelCatalog).values(is_default=False))
        from .. import settings
        settings.update({"MODEL_NAME": body.ollama_name})

    m = ModelCatalog(
        ollama_name=body.ollama_name,
        name_i18n_json=json.dumps({"tr": body.name_tr, "en": body.name_en}),
        desc_i18n_json=json.dumps({"tr": body.desc_tr, "en": body.desc_en}),
        strengths_json=json.dumps(body.strengths),
        speed=body.speed,
        is_vision=body.is_vision,
        enabled=body.enabled,
        internal=body.internal,
        is_default=body.is_default,
    )
    db.add(m)
    await db.commit()
    await db.refresh(m)
    return _model_dict(m, "tr", admin=True)


@router.patch("/admin/{model_id}")
async def admin_update_model(
    model_id: int,
    body: ModelUpdate,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    result = await db.execute(select(ModelCatalog).where(ModelCatalog.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(status_code=404, detail="Model bulunamadı")

    name_i18n = json.loads(m.name_i18n_json or "{}")
    desc_i18n = json.loads(m.desc_i18n_json or "{}")

    if body.name_tr is not None:
        name_i18n["tr"] = body.name_tr
    if body.name_en is not None:
        name_i18n["en"] = body.name_en
    if body.desc_tr is not None:
        desc_i18n["tr"] = body.desc_tr
    if body.desc_en is not None:
        desc_i18n["en"] = body.desc_en

    m.name_i18n_json = json.dumps(name_i18n)
    m.desc_i18n_json = json.dumps(desc_i18n)

    if body.strengths is not None:
        m.strengths_json = json.dumps(body.strengths)
    if body.speed is not None:
        m.speed = body.speed
    if body.enabled is not None:
        m.enabled = body.enabled
    if body.internal is not None:
        m.internal = body.internal
    if body.is_vision is not None:
        m.is_vision = body.is_vision

    # Model bazlı üretim ayarları (0 = temizle → global config'e dön)
    if body.num_ctx is not None:
        m.num_ctx = body.num_ctx or None
        m.tune_auto = False  # manuel müdahale — otomatik hesap dokunmasın
    if body.num_gpu is not None:
        m.num_gpu = body.num_gpu or None
        m.tune_auto = False
    if body.tune_auto is not None:
        m.tune_auto = body.tune_auto

    # Varsayılan değişikliği: diğerlerini sıfırla ve settings'e kaydet
    if body.is_default is True:
        from sqlalchemy import update as sqla_update
        await db.execute(
            sqla_update(ModelCatalog).values(is_default=False)
        )
        m.is_default = True
        from .. import settings
        settings.update({"MODEL_NAME": m.ollama_name})
    elif body.is_default is False and m.is_default:
        m.is_default = False

    await db.commit()
    return _model_dict(m, "tr", admin=True)


@router.delete("/admin/{model_id}")
async def admin_delete_model(
    model_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    result = await db.execute(select(ModelCatalog).where(ModelCatalog.id == model_id))
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(status_code=404, detail="Model bulunamadı")
    was_default = m.is_default
    await db.delete(m)
    await db.commit()
    if was_default:
        next_default = (await db.execute(
            select(ModelCatalog).where(ModelCatalog.enabled == True).order_by(ModelCatalog.id)
        )).scalars().first()
        if next_default:
            next_default.is_default = True
            await db.commit()
            from .. import settings
            settings.update({"MODEL_NAME": next_default.ollama_name})
    return {"deleted": True}



@router.post("/admin/retune")
async def admin_retune(admin: User = Depends(require_admin)):
    """Otomatik moddaki (tune_auto=True) modellerin katalog override'larını
    temizler: bağlam global ayardan gelir, GPU dağılımını Ollama yapar.
    Manuel ayarlanmış modellere dokunulmaz (bkz. services/model_tuner.py)."""
    from ..services.model_tuner import auto_tune_models
    cleared = await auto_tune_models()
    return {"retuned": True, "cleared": cleared}


# ── Ollama sistem yönetimi (admin) ────────────────────────────────────────────

@router.get("/admin/status")
async def admin_ollama_status(admin: User = Depends(require_admin)):
    """Çalışan (VRAM'de yüklü) + diskte yüklü modeller — sağlık/VRAM paneli için."""
    from ..services import strata
    running = await chat.running_models()
    installed = await chat.list_models()  # [{name, size}]
    try:
        strata_models = await strata.status()  # [{name, title, up, profile}]
    except Exception:
        strata_models = []
    return {"running": running, "installed": installed, "strata": strata_models}


@router.post("/admin/uninstall")
async def admin_uninstall(name: str = Body(..., embed=True), admin: User = Depends(require_admin)):
    """Modeli Ollama'dan (diskten) kaldır. NOT: /admin/{id} (int) ile çakışmasın diye POST."""
    if not await chat.delete_model(name):
        raise HTTPException(status_code=502, detail="Model silinemedi (Ollama erişilemiyor olabilir)")
    return {"deleted": True}


@router.post("/admin/pull")
async def admin_pull(name: str = Body(..., embed=True), admin: User = Depends(require_admin)):
    """Modeli indir — ilerleme SSE ile akar."""
    async def gen():
        try:
            async for ev in chat.pull_model_stream(name):
                yield _sse(ev)
            # İndirme bitti — otomatik moddaki modellerde override kalmasın
            try:
                from ..services.model_tuner import auto_tune_models
                await auto_tune_models()
            except Exception:
                pass
        except chat.OllamaError as e:
            yield _sse({"status": "error", "error": str(e)})
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ── Sistem monitörü ve model yönetimi ───────────────────────────────────────────

class SystemStats(BaseModel):
    # Değer ölçülemiyorsa None döner (ör. ana makine telemetrisi kapalı) — UI "—" gösterir.
    telemetry_source: str | None = None  # host | local | none
    cpu_usage: float | None = None  # Ollama süreçleri, tüm çekirdeklere normalize
    cpu_count: int | None = None
    cpu_cores_usage: list[float] | None = None
    system_cpu_usage: float | None = None
    memory_usage: float | None = None
    memory_used_gb: float | None = None
    memory_total_gb: float | None = None
    ram_private_gb: float | None = None
    system_ram_used_gb: float | None = None
    system_ram_usage_percent: float | None = None
    vram_usage: float | None = None
    vram_used_gb: float | None = None
    vram_used_mb: float | None = None
    vram_total_gb: float | None = None
    vram_total_mb: float | None = None
    gpu_usage: float | None = None
    ollama_gpu_usage: float | None = None
    gpu_name: str | None = None
    gpu_memory_used_gb: float | None = None
    disk_usage: float | None = None
    disk_used_gb: float | None = None
    disk_total_gb: float | None = None
    disk_free_gb: float | None = None
    disk_read_mbs: float | None = None
    disk_write_mbs: float | None = None
    active_processes: int = 0
    process_names: list[str] | None = None
    running_model: str | None = None
    running_models: list[dict] | None = None
    ollama_online: bool = True
    uptime_seconds: int | None = None
    platform: str | None = None
    is_loading: bool | None = None
    loading_model: str | None = None


class SystemUnloadRequest(BaseModel):
    model: str


class SystemReloadRequest(BaseModel):
    model: str


class SystemActionResponse(BaseModel):
    ok: bool
    note: str | None = None


@router.get("/admin/system/stats", response_model=SystemStats)
async def admin_system_stats(admin: User = Depends(require_admin)):
    """Ollama süreç ve LLM kaynak kullanım istatistikleri."""
    from ..services.system_stats import gather

    return await gather()


@router.get("/admin/system/models")
async def admin_system_models(admin: User = Depends(require_admin)):
    """Ollama yüklü modeller ve bellek (VRAM + RAM) kullanım durumları."""
    try:
        installed = await chat.list_models()
    except Exception:
        installed = []

    try:
        running = await chat.running_models()
    except Exception:
        running = []

    def _norm(name: str | None) -> str:
        name = (name or "").strip()
        if name and ":" not in name.rsplit("/", 1)[-1]:
            name += ":latest"
        return name

    running_map = {_norm(r.get("name") or r.get("model")): r for r in running}

    vram_total_mb = 0
    try:
        from ..services.model_tuner import detect_vram_mb
        vram_total_mb = (await asyncio.to_thread(detect_vram_mb)) or getattr(config, "GPU_VRAM_MB", 0) or 16384
    except Exception:
        vram_total_mb = getattr(config, "GPU_VRAM_MB", 0) or 16384
    vram_total_bytes = int(vram_total_mb * 1024 * 1024)

    out = []
    for m in installed:
        raw_name = m.get("name", "")
        norm_name = _norm(raw_name)
        run_info = running_map.get(norm_name)

        is_loaded = run_info is not None
        vram_used = run_info.get("size_vram", 0) if run_info else 0
        tot_size = run_info.get("size", 0) if run_info else m.get("size", 0)
        ram_used = max(0, tot_size - vram_used) if is_loaded else 0

        out.append({
            "name": raw_name,
            "size": m.get("size", 0),
            "size_gb": round(m.get("size", 0) / (1024 ** 3), 2),
            "vram_used": vram_used,
            "vram_used_mb": round(vram_used / (1024 * 1024), 1),
            "vram_used_gb": round(vram_used / (1024 ** 3), 2),
            "ram_used": ram_used,
            "ram_used_mb": round(ram_used / (1024 * 1024), 1),
            "ram_used_gb": round(ram_used / (1024 ** 3), 2),
            "vram_total": vram_total_bytes,
            "is_loaded": is_loaded,
            "expires_at": run_info.get("expires_at") if run_info else None,
        })
    return out


@router.post("/admin/system/unload", response_model=SystemActionResponse)
async def admin_system_unload(body: SystemUnloadRequest, admin: User = Depends(require_admin)):
    """Modeli bellekten boşalt (keep_alive=0) ve /api/ps'ten düşmesini bekle."""
    import asyncio
    import httpx
    from ..services import model_gate

    model_name = body.model.strip()
    from ..services import strata
    if strata.is_strata(model_name):
        if model_gate.strata_busy():
            return {"ok": False, "note": "Strata şu an kullanımda; iş bitince tekrar deneyin."}
        try:
            await strata.unload(model_name)
            chat.invalidate_models_cache()
            return {"ok": True, "note": f"'{model_name}' (Strata) bellekten çıkarıldı; sunucu açık, sonraki istekte yeniden yüklenir."}
        except Exception as e:
            return {"ok": False, "note": f"Hata: {e}"}
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            await model_gate._unload(client, model_name)
            norm = model_gate._norm(model_name)
            if norm != model_name:
                await model_gate._unload(client, norm)

            for _ in range(25):
                loaded = await model_gate._loaded_models(client)
                if loaded is None or (model_name not in loaded and norm not in {model_gate._norm(n) for n in loaded}):
                    chat.invalidate_models_cache()
                    return {"ok": True, "note": f"'{model_name}' modeli bellekten başarıyla çıkarıldı."}
                await asyncio.sleep(0.4)

        chat.invalidate_models_cache()
        busy = model_gate._norm(model_name) in model_gate.stats()["api_models"]
        return {
            "ok": True,
            "note": "Model boşaltma isteği iletildi." if not busy else "Model şu an kullanımda; istek bitince boşalacak.",
        }
    except Exception as e:
        chat.invalidate_models_cache()
        log.warning("Model boşaltılamadı: %s - %s", model_name, e)
        return {"ok": False, "note": f"Hata: {e}"}


class BenchmarkRequest(BaseModel):
    model: str = Field(min_length=1)
    num_predict: int = Field(default=256, ge=32, le=2048)
    unload_after: bool = True


_BENCH_PROMPT = (
    "Explain step by step how a hash map works internally: hashing, buckets, "
    "collision handling (chaining vs open addressing), load factor and resizing. "
    "Then write a minimal Python implementation with get/put/delete."
)


async def _strata_benchmark(body: BenchmarkRequest) -> dict:
    """Strata modeli hız testi. Kapıdan geçer (Ollama boşaltılır, Strata modeli gerekirse
    yüklenir — bu süre load_s olarak raporlanır); hızlar Strata'nın kendi
    'timings' sayaçlarındandır. Düşünme kapalı: num_predict tokenın tamamı yanıta gider."""
    import time
    import httpx
    from ..services import model_gate, strata

    was_up = await strata.is_loaded(body.model)
    req = {"model": strata._key(body.model), "stream": False, "max_tokens": body.num_predict,
           "temperature": 0, "seed": 42,
           "chat_template_kwargs": {"enable_thinking": False},
           "messages": [{"role": "user", "content": _BENCH_PROMPT}]}
    t_gate = time.perf_counter()
    try:
        async with model_gate.internal(body.model):
            load_s = time.perf_counter() - t_gate
            async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, read=900.0)) as client:
                t0 = time.perf_counter()
                r = await client.post(f"{strata.base_url(body.model)}/v1/chat/completions",
                                      json=req, headers=strata.headers(body.model))
                wall = time.perf_counter() - t0
            if r.status_code != 200:
                return {"model": body.model, "ok": False,
                        "note": f"Strata hatası {r.status_code}: {r.text[:200]}"}
            d = r.json()
            if body.unload_after:
                await strata.unload(body.model)
                chat.invalidate_models_cache()
    except strata.StrataError as e:
        return {"model": body.model, "ok": False, "note": str(e)}
    except httpx.TimeoutException:
        return {"model": body.model, "ok": False, "note": "Zaman aşımı (15 dk)."}
    finally:
        strata.touch()

    tm = d.get("timings") or {}
    usage = d.get("usage") or {}
    ev_n = tm.get("predicted_n") or usage.get("completion_tokens", 0)
    pe_n = tm.get("prompt_n") or usage.get("prompt_tokens", 0)
    gen = tm.get("predicted_per_second")
    if gen is None and tm.get("predicted_ms"):
        gen = ev_n / (tm["predicted_ms"] / 1000)
    pp = tm.get("prompt_per_second")
    if pp is None and tm.get("prompt_ms"):
        pp = pe_n / (tm["prompt_ms"] / 1000)
    return {
        "model": body.model,
        "ok": True,
        "engine": "strata",
        "gen_tps": round(gen, 1) if gen else None,
        "prompt_tps": round(pp, 1) if pp else None,
        "eval_count": ev_n,
        "prompt_eval_count": pe_n,
        "load_s": 0.0 if was_up else round(load_s, 2),
        "total_s": round(wall, 2),
        "num_ctx": config.STRATA_NUM_CTX,
        "num_gpu": None,
        "gpu_pct": None,
        "note": "Strata modeli zaten yüklüydü" if was_up else "Strata modeli yüklendi (yükleme süresi dahil)",
    }


@router.post("/admin/benchmark")
async def admin_benchmark(body: BenchmarkRequest, admin: User = Depends(require_admin),
                          db: AsyncSession = Depends(get_session)):
    """Modelin gerçek token/s hızını ölç (Ollama'nın kendi sayaçlarıyla).

    Sohbetteki gerçek ayarlar kullanılır (katalog num_ctx/num_gpu, yoksa NUM_CTX).
    Büyük model sırasına (model_gate) girer; bittiğinde istenirse model boşaltılır.
    """
    import time
    import httpx
    from ..services import model_gate, strata
    from ..services.model_tuner import model_overrides

    if strata.is_strata(body.model):
        return await _strata_benchmark(body)

    host = config.OLLAMA_HOST
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, read=900.0)) as client:
        # Embedding modelleri metin üretemez — atla.
        try:
            r = await client.post(f"{host}/api/show", json={"model": body.model})
            caps = (r.json().get("capabilities") or []) if r.status_code == 200 else []
        except Exception:
            caps = []
        if caps and "completion" not in caps:
            return {"model": body.model, "ok": False, "skipped": True,
                    "note": "Metin üretmeyen model (embedding) — test edilmedi."}

        ctx, gpu = await model_overrides(db, body.model)
        options = {"num_ctx": ctx or config.NUM_CTX, "num_predict": body.num_predict,
                   "temperature": 0, "seed": 42}
        if gpu:
            options["num_gpu"] = gpu
        payload = {"model": body.model, "stream": False, "options": options,
                   "keep_alive": "5m",
                   "messages": [{"role": "user", "content": _BENCH_PROMPT}]}

        async with model_gate.internal(body.model):
            t0 = time.perf_counter()
            try:
                r = await client.post(f"{host}/api/chat", json=payload)
            except httpx.TimeoutException:
                return {"model": body.model, "ok": False, "note": "Zaman aşımı (15 dk)."}
            wall = time.perf_counter() - t0
            if r.status_code != 200:
                return {"model": body.model, "ok": False,
                        "note": f"Ollama hatası {r.status_code}: {r.text[:200]}"}
            d = r.json()
            # Yükleme sonrası GPU/CPU dağılımı (keep_alive=0 olsa da yanıt anında listede)
            size = size_vram = 0
            try:
                ps = (await client.get(f"{host}/api/ps")).json().get("models", [])
                row = next((m for m in ps if model_gate._norm(m.get("name")) == model_gate._norm(body.model)), None)
                if row:
                    size, size_vram = row.get("size", 0), row.get("size_vram", 0)
            except Exception:
                pass
            if body.unload_after:
                await model_gate._unload(client, body.model)

    ns = 1e9
    ev_n, ev_d = d.get("eval_count", 0), d.get("eval_duration", 0)
    pe_n, pe_d = d.get("prompt_eval_count", 0), d.get("prompt_eval_duration", 0)
    return {
        "model": body.model,
        "ok": True,
        "gen_tps": round(ev_n / (ev_d / ns), 1) if ev_d else None,        # üretim hızı
        "prompt_tps": round(pe_n / (pe_d / ns), 1) if pe_d else None,     # prompt işleme hızı
        "eval_count": ev_n,
        "prompt_eval_count": pe_n,
        "load_s": round(d.get("load_duration", 0) / ns, 2),
        "total_s": round(wall, 2),
        "num_ctx": options["num_ctx"],
        "num_gpu": options.get("num_gpu"),
        "gpu_pct": round(size_vram / size * 100) if size else None,
    }


@router.post("/admin/system/reload", response_model=SystemActionResponse)
async def admin_system_reload(body: SystemReloadRequest, admin: User = Depends(require_admin)):
    """Modeli belleğe yükle (büyük modeller dahil, 300s zaman aşımı)."""
    import httpx
    from ..services.system_stats import set_model_loading
    from ..services import model_gate

    model_name = body.model.strip()
    set_model_loading(model_name)
    try:
        async with httpx.AsyncClient(timeout=300.0) as client:
            # 1. Bellek taşmasını önlemek için önceki farklı çalışan modelleri boşalt
            try:
                loaded = await model_gate._loaded_models(client)
                if loaded:
                    target_norm = model_gate._norm(model_name)
                    for n in loaded:
                        if model_gate._norm(n) != target_norm:
                            log.info("Yeni model öncesi bellek boşaltılıyor: %s", n)
                            await model_gate._unload(client, n)
            except Exception as e:
                log.warning("Önceki modeller boşaltılırken hata: %s", e)

            # 2. Modeli preload et (keep_alive: -1 ile süresiz tut)
            # Ollama resmi preload: prompt="" ve stream=False
            payload = {"model": model_name, "prompt": "", "keep_alive": -1, "stream": False}
            r = await client.post(f"{config.OLLAMA_HOST}/api/generate", json=payload)
            if r.status_code != 200:
                # Embedding modelleri generate kabul etmeyebilir, embed uç noktasını dene
                r = await client.post(
                    f"{config.OLLAMA_HOST}/api/embed",
                    json={"model": model_name, "input": "", "keep_alive": -1},
                )

            chat.invalidate_models_cache()

            if r.status_code == 200:
                return {"ok": True, "note": f"'{model_name}' başarıyla belleğe yüklendi."}
            else:
                return {"ok": False, "note": f"Ollama yükleme hatası ({r.status_code}): {r.text[:150]}"}
    except httpx.TimeoutException:
        chat.invalidate_models_cache()
        return {"ok": False, "note": f"'{model_name}' yüklenirken zaman aşımı oluştu (5 dakika)."}
    except Exception as e:
        chat.invalidate_models_cache()
        log.warning("Model yeniden yükleme hatası: %s - %s", model_name, e)
        return {"ok": False, "note": f"Hata: {e}"}
    finally:
        set_model_loading(None)
