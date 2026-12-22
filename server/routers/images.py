"""Gorsel uretim API'si (ComfyUI). Yetki kurallari: server/safety/permissions.py."""
import asyncio
import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config
from ..auth_v2 import current_user
from ..auth_v2 import audit
from ..database import GeneratedImage, ImageUpload, User, get_session
from ..services import image_jobs, image_store
from ..services.comfy_client import ComfyClient
from ..safety.permissions import (allowed_presets, can_generate, can_nsfw, can_use_preset,
                                  can_use_video)
from ..services.image_presets import (EDIT_PRESET, MAX_EDIT_SOURCES, PRESETS, QUALITIES,
                                      SENSITIVE_PRESETS, LoraRef)
from ..services.video_presets import (DEFAULT_DURATION, MAX_VIDEO_SOURCES, VIDEO_DURATIONS,
                                      VIDEO_PRESET, VIDEO_PRESETS, VIDEO_QUALITIES, frame_count,
                                      video_size)
from ..services.workflow_builder import build, build_edit, build_video, validate

router = APIRouter(prefix="/api/v2/images", tags=["images"])

PresetIn = Literal["auto", "zimage", "qwen", "qwen21"]
QualityIn = Literal["fast", "quality", "max"]
AspectIn = Literal["1:1", "3:4", "4:3", "16:9", "9:16"]


class LoraIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    strength: float = Field(1.0, ge=-2.0, le=2.0)


class SourceIn(BaseModel):
    kind: Literal["image", "upload"]
    id: str = Field(min_length=1, max_length=36)


class JobIn(BaseModel):
    request: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    preset: PresetIn = "auto"
    quality: QualityIn = "quality"
    aspect: AspectIn | None = None
    seed: int | None = Field(None, ge=0, le=2**32 - 1)
    loras: list[LoraIn] = Field(default_factory=list, max_length=3)
    skip_craft: bool = False
    negative: str | None = Field(None, max_length=2000)
    chat_id: str | None = Field(None, max_length=36)
    mode: Literal["generate", "edit", "video"] = "generate"
    sources: list[SourceIn] = Field(default_factory=list, max_length=MAX_EDIT_SOURCES)
    duration_s: Literal[3, 5, 10] = DEFAULT_DURATION   # yalniz video



def get_comfy() -> ComfyClient:
    return ComfyClient()


async def require_image_user(user: User = Depends(current_user)) -> User:
    if not config.IMAGE_GEN_ENABLED:
        raise HTTPException(status_code=503, detail="Görsel üretim kapalı")
    if not can_generate(user):
        raise HTTPException(status_code=403, detail="Görsel üretim yetkiniz yok")
    return user


def _iso(dt):
    return dt.isoformat() if dt else None


def job_dict(row: GeneratedImage) -> dict:
    return {
        "id": row.id, "status": row.status, "preset": row.preset, "quality": row.quality,
        "aspect": row.aspect, "title": row.title, "user_prompt": row.user_prompt,
        "final_prompt": row.final_prompt, "negative_prompt": row.negative_prompt,
        "seed": row.seed, "width": row.width, "height": row.height,
        "loras": json.loads(row.loras_json or "[]"), "error": row.error,
        "elapsed_ms": row.elapsed_ms, "created_at": _iso(row.created_at),
        "finished_at": _iso(row.finished_at), "chat_id": row.chat_id,
        "mode": row.mode or "generate", "parent_id": row.parent_id,
        "sources": json.loads(row.source_json or "[]"), "duration_s": row.duration_s,
    }


async def _own_row(image_id: str, user: User, db: AsyncSession) -> GeneratedImage:
    row = await db.get(GeneratedImage, image_id)
    if row is None or (row.user_id != user.id and user.role != "admin"):
        raise HTTPException(status_code=404, detail="Görsel bulunamadı")
    return row


_info_cache: dict = {"at": 0.0, "data": None}


async def _object_info(comfy: ComfyClient) -> dict | None:
    if _info_cache["data"] is not None and time.monotonic() - _info_cache["at"] < 60:
        return _info_cache["data"]
    try:
        data = await comfy.object_info()
    except Exception:  # noqa: BLE001
        return None
    _info_cache.update(at=time.monotonic(), data=data)
    return data


def _video_problems(info: dict | None, source: str | None = None) -> list[str]:
    """Video grafigi kurulu ComfyUI'da calisir mi? Dosyalar kaliteden bagimsizdir: tek kontrol yeter."""
    if not info:
        return ["ComfyUI çevrimdışı"]
    try:
        w, h = video_size("fast", "16:9")
        return validate(build_video(VIDEO_PRESETS[VIDEO_PRESET], "x", "", w, h,
                                    frame_count(DEFAULT_DURATION), 0, source), info)
    except Exception:  # noqa: BLE001  bozuk object_info -> 500 yerine "yok" say
        return ["Doğrulama hatası"]


@router.get("/presets")
async def presets(user: User = Depends(require_image_user),
                  comfy: ComfyClient = Depends(get_comfy)):
    online = await comfy.health()
    info = await _object_info(comfy) if online else None
    loras: list[str] = []
    if online:
        try:
            loras = await comfy.list_models("loras")
        except Exception:  # noqa: BLE001
            loras = []
    out = []
    allowed = set(allowed_presets(user))
    for p in PRESETS.values():
        if p.key not in allowed:
            continue
        available, missing = [], []
        for q in QUALITIES:
            w, h = p.resolutions["1:1"]
            if info:
                try:
                    problems = validate(build(p, q, "x", "", w, h, 0, []), info)
                except Exception:  # noqa: BLE001  bozuk object_info -> 500 yerine "yok" say
                    problems = ["Doğrulama hatası"]
            else:
                problems = ["ComfyUI çevrimdışı"]
            if problems:
                missing.extend(x for x in problems if x not in missing)
            else:
                available.append(q)
        supports_edit = False
        if p.supports_edit and info and available:
            try:
                supports_edit = not validate(build_edit(p, "x", ["x.png"], 512, 512, 0, []), info)
            except Exception:  # noqa: BLE001
                supports_edit = False
        out.append({"key": p.key, "label": p.label, "description": p.description,
                    "aspects": list(p.resolutions), "supports_negative": p.supports_negative,
                    "available_qualities": available, "missing": missing,
                    "sensitive": p.key in SENSITIVE_PRESETS, "supports_edit": supports_edit})
    edit = next((x for x in out if x["key"] == EDIT_PRESET and x["supports_edit"]), None)
    video_ok = can_use_video(user)
    video_missing = _video_problems(info) if video_ok else []
    video_available = video_ok and not video_missing
    return {"comfy_online": online, "allow_nsfw": can_nsfw(user), "presets": out, "loras": loras,
            "edit_available": edit is not None,
            "edit_qualities": edit["available_qualities"] if edit else [],
            "video_available": video_available,
            "video_from_image": video_available and not _video_problems(info, "x.png"),
            "video_qualities": list(VIDEO_QUALITIES) if video_ok else [],
            "video_durations": list(VIDEO_DURATIONS) if video_ok else [],
            "video_missing": video_missing}


async def _check_sources(sources: list[SourceIn], user: User, db: AsyncSession) -> None:
    """Kaynaklar bu kullaniciya ait GORSELLER olmali (admin dahil: baskasinin gorseli duzenlenmez)."""
    for src in sources:
        if src.kind == "image":
            row = await db.get(GeneratedImage, src.id)
            ok = (row is not None and row.user_id == user.id and row.status == "done"
                  and row.mode != "video")
        else:
            row = await db.get(ImageUpload, src.id)
            ok = row is not None and row.user_id == user.id
        if not ok:
            raise HTTPException(status_code=404, detail="Kaynak görsel bulunamadı")


async def _create_video_job(body: JobIn, user: User, db: AsyncSession) -> dict:
    if body.quality not in VIDEO_QUALITIES:
        raise HTTPException(status_code=422, detail="Video için bu kalite desteklenmiyor")
    if len(body.sources) > MAX_VIDEO_SOURCES:
        raise HTTPException(status_code=422, detail="Video için en fazla bir kaynak görsel kullanılabilir")
    if not can_use_video(user):
        raise HTTPException(status_code=403, detail="Video modeli için izniniz yok")
    await _check_sources(body.sources, user, db)
    job_id = await image_jobs.enqueue(
        user_id=user.id, request=body.request, quality=body.quality, aspect=body.aspect,
        seed=body.seed, allow_nsfw=can_nsfw(user), skip_craft=body.skip_craft,
        chat_id=body.chat_id, mode="video", duration_s=body.duration_s,
        sources=[s.model_dump() for s in body.sources],
    )
    if body.sources:
        try:
            await audit("video_from_image", user_id=user.id,
                        detail=",".join(f"{s.kind}:{s.id}" for s in body.sources))
        except Exception:  # noqa: BLE001 - denetim kaydi isi engellemez
            pass
    return {"job_id": job_id}


@router.post("/jobs")
async def create_job(body: JobIn, user: User = Depends(require_image_user),
                     db: AsyncSession = Depends(get_session)):
    if body.mode == "video":
        return await _create_video_job(body, user, db)
    if body.mode == "edit":
        if not body.sources:
            raise HTTPException(status_code=422, detail="Düzenleme için kaynak görsel gerekli")
        if not can_use_preset(user, EDIT_PRESET):
            raise HTTPException(status_code=403, detail="Düzenleme modeli için izniniz yok")
        await _check_sources(body.sources, user, db)
        job_id = await image_jobs.enqueue(
            user_id=user.id, request=body.request, quality=body.quality, seed=body.seed,
            allow_nsfw=can_nsfw(user), skip_craft=body.skip_craft, chat_id=body.chat_id,
            mode="edit", sources=[s.model_dump() for s in body.sources],
        )
        try:
            await audit("image_edit", user_id=user.id,
                        detail=",".join(f"{s.kind}:{s.id}" for s in body.sources))
        except Exception:  # noqa: BLE001 - denetim kaydi isi engellemez
            pass
        return {"job_id": job_id}
    if not can_use_preset(user, body.preset):
        raise HTTPException(status_code=403, detail="Bu model için izniniz yok")
    job_id = await image_jobs.enqueue(
        user_id=user.id, request=body.request, preset=body.preset, quality=body.quality,
        aspect=body.aspect, seed=body.seed,
        loras=[LoraRef(x.name, x.strength) for x in body.loras],
        allow_nsfw=can_nsfw(user), skip_craft=body.skip_craft, negative=body.negative,
        chat_id=body.chat_id,
    )
    return {"job_id": job_id}


async def _prune_uploads(db: AsyncSession, user_id: int) -> None:
    """Saklama suresi dolan yuklemeleri sil (bekleyen/calisan islerin kaynaklari haric)."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=config.IMAGE_UPLOAD_TTL_HOURS)
    old = (await db.execute(select(ImageUpload).where(
        ImageUpload.user_id == user_id, ImageUpload.created_at < cutoff))).scalars().all()
    if not old:
        return
    active = (await db.execute(select(GeneratedImage.source_json).where(
        GeneratedImage.user_id == user_id,
        GeneratedImage.status.in_(("queued", "running"))))).scalars().all()
    in_use = {x.get("id") for raw in active for x in json.loads(raw or "[]") if x.get("kind") == "upload"}
    for up in old:
        if up.id in in_use:
            continue
        image_store.delete(up.file_path)
        await db.delete(up)
    await db.commit()


@router.post("/uploads")
async def upload_source(file: UploadFile = File(...), user: User = Depends(require_image_user),
                        db: AsyncSession = Depends(get_session)):
    data = await file.read(config.IMAGE_UPLOAD_MAX_BYTES + 1)
    upload_id = uuid.uuid4().hex
    try:
        rel, w, h = await asyncio.to_thread(image_store.save_upload, user.id, upload_id, data)
    except image_store.UploadError as e:
        raise HTTPException(status_code=413 if "büyük" in str(e) else 400, detail=str(e))
    db.add(ImageUpload(id=upload_id, user_id=user.id, file_path=rel, width=w, height=h))
    await db.commit()
    await _prune_uploads(db, user.id)
    return {"upload_id": upload_id, "width": w, "height": h}


@router.get("/uploads/{upload_id}/file")
async def upload_file(upload_id: str, user: User = Depends(require_image_user),
                      db: AsyncSession = Depends(get_session)):
    row = await db.get(ImageUpload, upload_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Görsel bulunamadı")
    try:
        path = image_store.resolve(row.file_path)
    except ValueError:
        raise HTTPException(status_code=404, detail="Dosya yok")
    if not path.exists():
        raise HTTPException(status_code=404, detail="Dosya yok")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/jobs")
async def list_jobs(user: User = Depends(require_image_user),
                    db: AsyncSession = Depends(get_session)):
    rows = (await db.execute(
        select(GeneratedImage)
        .where(
            GeneratedImage.user_id == user.id,
            GeneratedImage.status.in_(("queued", "running")),
        )
        .order_by(GeneratedImage.created_at.desc(), GeneratedImage.id.desc())
        .limit(20)
    )).scalars().all()
    items = []
    for r in rows:
        prog = image_jobs.progress(r.id) or {}
        items.append({**job_dict(r), "stage": prog.get("stage"), "progress": prog.get("progress")})
    return {"jobs": items}


@router.get("/jobs/{image_id}")
async def get_job(image_id: str, user: User = Depends(require_image_user),
                  db: AsyncSession = Depends(get_session)):
    row = await _own_row(image_id, user, db)
    prog = image_jobs.progress(image_id) or {}
    return {**job_dict(row), "stage": prog.get("stage"), "progress": prog.get("progress")}


@router.post("/jobs/{image_id}/cancel")
async def cancel_job(image_id: str, user: User = Depends(require_image_user),
                     db: AsyncSession = Depends(get_session)):
    await _own_row(image_id, user, db)
    return {"cancelled": await image_jobs.cancel(image_id)}


@router.get("")
async def gallery(limit: int = 60, offset: int = 0, user: User = Depends(require_image_user),
                  db: AsyncSession = Depends(get_session)):
    limit = max(1, min(limit, 100))
    rows = (await db.execute(
        select(GeneratedImage)
        .where(GeneratedImage.user_id == user.id, GeneratedImage.status == "done")
        .order_by(GeneratedImage.created_at.desc(), GeneratedImage.id.desc())
        .limit(limit).offset(max(0, offset))
    )).scalars().all()
    return {"images": [job_dict(r) for r in rows]}


@router.get("/{image_id}/file")
async def image_file(image_id: str, thumb: bool = False, user: User = Depends(require_image_user),
                     db: AsyncSession = Depends(get_session)):
    row = await _own_row(image_id, user, db)
    rel = row.thumb_path if thumb else row.file_path
    if not rel:
        raise HTTPException(status_code=404, detail="Dosya yok")
    try:
        path = image_store.resolve(rel)
    except ValueError:  # IMAGES_DIR disina isaret eden yol -> sunma, 404 don
        raise HTTPException(status_code=404, detail="Dosya yok")
    if not path.exists():
        raise HTTPException(status_code=404, detail="Dosya yok")
    media = "image/webp" if thumb else "video/mp4" if image_store.is_video(rel) else "image/png"
    # Video oynaticisi Range ister; FileResponse 206/416'yi kendisi yonetir.
    return FileResponse(path, media_type=media,
                        headers={"Cache-Control": "private, max-age=86400"})


@router.delete("/{image_id}")
async def delete_image(image_id: str, user: User = Depends(require_image_user),
                       db: AsyncSession = Depends(get_session)):
    row = await _own_row(image_id, user, db)
    if row.status in ("queued", "running"):
        await image_jobs.cancel(image_id)
    image_store.delete(row.file_path, row.thumb_path)
    await db.delete(row)
    await db.commit()
    return {"deleted": True}
