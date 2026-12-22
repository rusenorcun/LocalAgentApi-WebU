"""Gorsel uretim API'si: dis istemciler (CLI ajanlar, OpenCode, MCP) icin API anahtariyla giris kapisi.

Ayni kuyruk ve pipeline kullanilir (image_jobs); yalnizca kimlik ve teslim bicimi farklidir.
Dosyayi istemcinin diskine SUNUCU yazmaz: istemci /file ucundan indirir.
"""
import asyncio
import base64
import logging
from dataclasses import dataclass
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, database
from ..auth_v2 import audit
from ..database import ApiKey, GeneratedImage, User, get_session
from ..services import image_jobs, image_store
from ..services.comfy_client import ComfyClient
from ..safety.permissions import can_generate, can_nsfw, can_use_preset
from .api_keys import current_user_by_api_key
from .images import AspectIn, PresetIn, QualityIn, _own_row, get_comfy, job_dict
from .ollama_openai import _extract_bearer

log = logging.getLogger(__name__)

PREFIX = "/api/v2/openai/v1/images"
router = APIRouter(prefix=PREFIX, tags=["images_api"])

DELIVERIES = ("file", "inline", "both")
_TERMINAL = ("done", "error", "cancelled")
_POLL_S = 0.5                       # testlerde kucultulur
_active: dict[int, set[str]] = {}   # api_key.id -> aktif is id'leri (bellek; yeniden baslatmada init_db isleri kapatir)


@dataclass
class ApiCtx:
    user: User
    key: ApiKey
    delivery: str


def key_delivery(scopes: str | None) -> str | None:
    """Anahtarin scope'undan varsayilan teslim profili; None = bu anahtar gorsel uclarina erisemez."""
    if not scopes or not scopes.strip():
        return "both"                                  # bos = tam erisim
    allowed = {s.strip().lower() for s in scopes.split(",") if s.strip()}
    for d in DELIVERIES:
        if f"images:{d}" in allowed:
            return d
    if "images" in allowed:
        return "both"
    return None


async def api_ctx(request: Request, db: AsyncSession = Depends(get_session)) -> ApiCtx:
    if not config.IMAGE_GEN_ENABLED:
        raise HTTPException(status_code=503, detail="Görsel üretim kapalı")
    found = await current_user_by_api_key(_extract_bearer(request), db)
    if found is None:
        raise HTTPException(status_code=401, detail="Geçersiz API anahtarı.",
                            headers={"WWW-Authenticate": "Bearer"})
    user, key = found
    delivery = key_delivery(key.scopes)
    if delivery is None:
        raise HTTPException(status_code=403, detail="Bu API anahtarının görsel üretim kapsamı yok")
    if not can_generate(user):
        raise HTTPException(status_code=403, detail="Görsel üretim yetkiniz yok")
    return ApiCtx(user=user, key=key, delivery=delivery)


class GenerationIn(BaseModel):
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    preset: PresetIn = "auto"
    quality: QualityIn = "quality"
    aspect: AspectIn | None = None
    seed: int | None = Field(None, ge=0, le=2**32 - 1)
    skip_craft: bool = False
    negative: str | None = Field(None, max_length=2000)
    delivery: Literal["file", "inline", "both"] | None = None
    wait: bool = False
    wait_timeout_s: int = Field(600, ge=1, le=900)
    n: Literal[1] = 1


_PENDING = "pending:"


async def _prune_finished(db: AsyncSession, key_id: int) -> None:
    """Bitmis isleri sayactan dusurur. Yalniz DB'de bittigi dogrulananlari siler: await sirasinda
    es zamanli bir istegin ekledigi kayit/rezervasyon asla silinmez."""
    ids = _active.get(key_id)
    real = {i for i in (ids or ()) if not i.startswith(_PENDING)}
    if not real:
        return
    still = set((await db.execute(
        select(GeneratedImage.id).where(GeneratedImage.id.in_(real),
                                        GeneratedImage.status.in_(("queued", "running")))
    )).scalars().all())
    _active.get(key_id, set()).difference_update(real - still)


def _reserve_slot(key_id: int) -> str | None:
    """Limit kontrolu + rezervasyon TEK adimda (arada await yok): es zamanli istekler limiti asamaz."""
    ids = _active.setdefault(key_id, set())
    if len(ids) >= config.IMAGE_API_MAX_ACTIVE:
        return None
    token = _PENDING + uuid.uuid4().hex
    ids.add(token)
    return token


async def _wait_done(job_id: str, timeout_s: int) -> GeneratedImage | None:
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout_s
    while True:
        async with database.async_session_maker() as s:
            row = await s.get(GeneratedImage, job_id)
        if row is None or row.status in _TERMINAL or loop.time() >= end:
            return row
        await asyncio.sleep(_POLL_S)


async def _own_image(image_id: str, user: User, db: AsyncSession) -> GeneratedImage:
    """Video isleri bu API'nin kapsami disinda: yokmus gibi davranilir (image/png diye sunulmaz)."""
    row = await _own_row(image_id, user, db)
    if row.mode == "video":
        raise HTTPException(status_code=404, detail="Görsel bulunamadı")
    return row


def _urls(job_id: str) -> tuple[str, str]:
    url = f"{PREFIX}/{job_id}/file"
    return url, f"{url}?variant=preview"


async def _result(row: GeneratedImage | None, delivery: str) -> dict:
    if row is None:
        raise HTTPException(status_code=404, detail="Görsel bulunamadı")
    if row.status in ("queued", "running"):
        return {"id": row.id, "status": "running"}
    if row.status != "done":
        return {"id": row.id, "status": row.status, "error": row.error}
    url, preview_url = _urls(row.id)
    out = {"id": row.id, "status": "done", "seed": row.seed, "preset": row.preset,
           "width": row.width, "height": row.height, "title": row.title,
           "url": url, "preview_url": preview_url}
    if delivery in ("inline", "both") and row.file_path:
        try:
            path = await asyncio.to_thread(image_store.ensure_preview, row.file_path)
            out["preview_b64"] = base64.b64encode(path.read_bytes()).decode("ascii")
        except (ValueError, OSError):
            log.warning("Onizleme uretilemedi: %s", row.id, exc_info=True)
    return out


@router.post("/generations")
async def generate(body: GenerationIn, wait: bool | None = Query(None),
                   ctx: ApiCtx = Depends(api_ctx), comfy: ComfyClient = Depends(get_comfy),
                   db: AsyncSession = Depends(get_session)):
    user = ctx.user
    if not can_use_preset(user, body.preset):
        raise HTTPException(status_code=403, detail="Bu model için izniniz yok")
    try:
        healthy = await comfy.health()
    except Exception:  # noqa: BLE001
        healthy = False
    if not healthy:
        raise HTTPException(status_code=503, detail="Görsel motoru (ComfyUI) çalışmıyor")
    await _prune_finished(db, ctx.key.id)
    token = _reserve_slot(ctx.key.id)
    if token is None:
        raise HTTPException(status_code=429, detail="Eşzamanlı görsel işi sınırına ulaşıldı",
                            headers={"Retry-After": "30"})
    try:
        job_id = await image_jobs.enqueue(
            user_id=user.id, request=body.prompt, preset=body.preset, quality=body.quality,
            aspect=body.aspect, seed=body.seed, allow_nsfw=can_nsfw(user),
            skip_craft=body.skip_craft, negative=body.negative, chat_id=None,
        )
    except BaseException:
        _active.get(ctx.key.id, set()).discard(token)
        raise
    ids = _active.setdefault(ctx.key.id, set())
    ids.discard(token)
    ids.add(job_id)
    try:
        await audit("image_api_job", user_id=user.id, username=user.username,
                    detail=f"key={ctx.key.name} preset={body.preset}")
    except Exception:  # noqa: BLE001
        log.warning("Audit 'image_api_job' basarisiz", exc_info=True)
    do_wait = body.wait if wait is None else wait
    if not do_wait:
        return {"id": job_id, "status": "queued"}
    row = await _wait_done(job_id, body.wait_timeout_s)
    return await _result(row, body.delivery or ctx.delivery)


@router.get("/jobs/{image_id}")
async def get_job(image_id: str, ctx: ApiCtx = Depends(api_ctx), db: AsyncSession = Depends(get_session)):
    row = await _own_image(image_id, ctx.user, db)
    prog = image_jobs.progress(image_id) or {}
    out = {**job_dict(row), "stage": prog.get("stage"), "progress": prog.get("progress")}
    if row.status == "done":
        out["url"], out["preview_url"] = _urls(row.id)
    return out


@router.post("/jobs/{image_id}/cancel")
async def cancel_job(image_id: str, ctx: ApiCtx = Depends(api_ctx), db: AsyncSession = Depends(get_session)):
    await _own_image(image_id, ctx.user, db)
    return {"cancelled": await image_jobs.cancel(image_id)}


@router.get("/{image_id}/file")
async def image_file(image_id: str, variant: Literal["full", "preview", "thumb"] = "full",
                     ctx: ApiCtx = Depends(api_ctx), db: AsyncSession = Depends(get_session)):
    row = await _own_image(image_id, ctx.user, db)
    if row.status != "done" or not row.file_path:
        raise HTTPException(status_code=404, detail="Dosya yok")
    try:
        if variant == "full":
            path, media = image_store.resolve(row.file_path), "image/png"
        elif variant == "thumb":
            if not row.thumb_path:
                raise HTTPException(status_code=404, detail="Dosya yok")
            path, media = image_store.resolve(row.thumb_path), "image/webp"
        else:
            path, media = await asyncio.to_thread(image_store.ensure_preview, row.file_path), "image/webp"
    except (ValueError, OSError):
        raise HTTPException(status_code=404, detail="Dosya yok")
    if not path.exists():
        raise HTTPException(status_code=404, detail="Dosya yok")
    return FileResponse(path, media_type=media, headers={"Cache-Control": "private, max-age=86400"})
