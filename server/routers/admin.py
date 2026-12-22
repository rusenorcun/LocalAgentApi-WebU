"""API v2 — Admin router: kullanıcı yönetimi, istatistik, audit log, ayarlar."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth_v2, config, settings
from ..auth_v2 import require_admin, audit
from ..database import AuditLog, Chat, Message, Session, User, get_session
from ..safety.permissions import allowed_presets, serialize_presets, video_granted
from ..services.image_presets import PRESETS, SENSITIVE_PRESETS
from ..services.video_presets import VIDEO_PRESET, VIDEO_PRESETS
from ..services.text_utils import valid_username

router = APIRouter(prefix="/api/v2/admin", tags=["admin"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _raw_presets(u: User) -> list[str] | None:
    raw = u.allowed_image_presets
    return None if raw is None else [x.strip() for x in raw.split(",") if x.strip()]


def _effective_presets(u: User) -> list[str]:
    """Izin penceresinin isaretli gosterecegi modeller: gorsel presetleri + (izinliyse) video."""
    return [*allowed_presets(u), *([VIDEO_PRESET] if video_granted(u) else [])]


def _presets_label(raw: str | None) -> str:
    return "varsayılan" if raw is None else (raw or "(hiçbiri)")


# ── Kullanıcılar ─────────────────────────────────────────────────────────────

def _user_dict(u: User, active_sessions: int = 0) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "role": u.role,
        "created_at": u.created_at.isoformat() if u.created_at else None,
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        "locked_until": u.locked_until.isoformat() if u.locked_until else None,
        "failed_attempts": u.failed_attempts,
        "active_sessions": active_sessions,
        "can_generate_images": bool(u.can_generate_images),
        "allowed_image_presets": _raw_presets(u),
        "effective_image_presets": _effective_presets(u),
    }


@router.get("/users")
async def list_users(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    result = await db.execute(select(User).order_by(User.created_at))
    users = result.scalars().all()

    # P4: N+1 yerine tek GROUP BY sorgusuyla aktif oturum sayıları
    sess_rows = await db.execute(
        select(Session.user_id, func.count())
        .where(
            Session.revoked == False,       # noqa: E712
            Session.expires_at > _utcnow(),
        )
        .group_by(Session.user_id)
    )
    active_map = {uid: cnt for uid, cnt in sess_rows.all()}

    return {"users": [_user_dict(u, active_map.get(u.id, 0)) for u in users]}


class AdminCreateUser(BaseModel):
    username: str
    password: str
    role: str = "user"
    can_generate_images: bool = True


@router.post("/users")
async def create_user(
    body: AdminCreateUser,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    if not valid_username(body.username):
        raise HTTPException(status_code=400, detail="Geçersiz kullanıcı adı (3-32, harf/rakam/._-)")
    if len(body.password) < 8:
        raise HTTPException(status_code=400, detail="Şifre en az 8 karakter olmalı")
    if body.role not in ("user", "admin"):
        raise HTTPException(status_code=400, detail="Geçersiz rol")

    existing = await db.execute(select(User).where(User.username == body.username))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Kullanıcı adı alınmış")

    user = User(
        username=body.username,
        pass_hash=auth_v2.hash_password(body.password),
        role=body.role,
        can_generate_images=body.can_generate_images,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    await audit("admin_create_user", user_id=admin.id, username=admin.username,
                detail=f"{user.username} ({user.role})")
    return _user_dict(user, active_sessions=0)


class RolePatch(BaseModel):
    role: str  # "user" | "admin"


@router.patch("/users/{user_id}/role")
async def set_role(
    user_id: int,
    body: RolePatch,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    if body.role not in ("user", "admin"):
        raise HTTPException(status_code=400, detail="Geçersiz rol")
    result = await db.execute(select(User).where(User.id == user_id))
    target = result.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı")
    if target.id == admin.id and body.role != "admin":
        raise HTTPException(status_code=400, detail="Kendi adminliğinizi kaldıramazsınız")
    target.role = body.role
    await db.commit()
    await audit("admin_set_role", user_id=admin.id, username=admin.username,
                detail=f"{target.username} → {body.role}")
    return {"username": target.username, "role": target.role}


class ImagePermsPatch(BaseModel):
    # Bilinmeyen alan (or. kaldirilan can_nsfw_images) sessizce yutulmaz: 422.
    model_config = ConfigDict(extra="forbid")

    can_generate_images: bool | None = None
    # Alan hic gonderilmezse dokunulmaz; null = varsayilana don; liste = tam izin kumesi.
    allowed_image_presets: list[str] | None = None


@router.patch("/users/{user_id}/image-perms")
async def set_image_perms(
    user_id: int,
    body: ImagePermsPatch,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    result = await db.execute(select(User).where(User.id == user_id))
    target = result.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı")
    preset_change = "allowed_image_presets" in body.model_fields_set
    if preset_change and body.allowed_image_presets is not None:
        unknown = [k for k in body.allowed_image_presets if k not in PRESETS and k not in VIDEO_PRESETS]
        if unknown:
            raise HTTPException(status_code=422, detail=f"Bilinmeyen model: {', '.join(unknown)}")
    old_presets = target.allowed_image_presets
    if body.can_generate_images is not None:
        target.can_generate_images = body.can_generate_images
    if preset_change:
        target.allowed_image_presets = (
            None if body.allowed_image_presets is None else serialize_presets(body.allowed_image_presets))
    await db.commit()
    await audit("admin_set_image_perms", user_id=admin.id, username=admin.username,
                detail=f"{target.username}: gen={target.can_generate_images}")
    if preset_change:
        await audit("admin_set_image_presets", user_id=admin.id, username=admin.username,
                    detail=f"{target.username}: {_presets_label(old_presets)} → "
                           f"{_presets_label(target.allowed_image_presets)}")
    return {"username": target.username,
            "can_generate_images": bool(target.can_generate_images),
            "allowed_image_presets": _raw_presets(target),
            "effective_image_presets": _effective_presets(target)}


@router.get("/image-presets")
async def image_preset_catalog(admin: User = Depends(require_admin)):
    """Statik preset katalogu (ComfyUI'dan bagimsiz): Admin > Kullanicilar > Modeller penceresi."""
    return [{"key": p.key, "label": p.label, "sensitive": p.key in SENSITIVE_PRESETS}
            for p in (*PRESETS.values(), *VIDEO_PRESETS.values())]


@router.post("/users/{user_id}/unlock")
async def unlock_user(
    user_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    result = await db.execute(select(User).where(User.id == user_id))
    target = result.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı")
    target.failed_attempts = 0
    target.locked_until = None
    await db.commit()
    await audit("admin_unlock", user_id=admin.id, username=admin.username,
                detail=target.username)
    return {"unlocked": True}


@router.delete("/users/{user_id}/sessions")
async def revoke_sessions(
    user_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    """Kullanıcının tüm aktif oturumlarını iptal et."""
    await db.execute(
        update(Session)
        .where(Session.user_id == user_id, Session.revoked == False)  # noqa: E712
        .values(revoked=True)
    )
    await db.commit()
    await audit("admin_revoke_sessions", user_id=admin.id, username=admin.username,
                detail=f"user_id={user_id}")
    return {"revoked": True}


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    result = await db.execute(select(User).where(User.id == user_id))
    target = result.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı")
    if target.id == admin.id:
        raise HTTPException(status_code=400, detail="Kendinizi silemezsiniz")
    await db.delete(target)
    await db.commit()
    await audit("admin_delete_user", user_id=admin.id, username=admin.username,
                detail=target.username)
    return {"deleted": True}


# ── İstatistik panosu ─────────────────────────────────────────────────────────

@router.get("/stats")
async def stats(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    now = _utcnow()
    day_ago = now - timedelta(days=1)
    week_ago = now - timedelta(days=7)

    total_users = (await db.execute(select(func.count()).select_from(User))).scalar() or 0
    total_chats = (await db.execute(select(func.count()).select_from(Chat))).scalar() or 0
    total_messages = (await db.execute(select(func.count()).select_from(Message))).scalar() or 0

    messages_24h = (await db.execute(
        select(func.count()).select_from(Message).where(Message.created_at >= day_ago)
    )).scalar() or 0

    messages_7d = (await db.execute(
        select(func.count()).select_from(Message).where(Message.created_at >= week_ago)
    )).scalar() or 0

    active_sessions = (await db.execute(
        select(func.count()).select_from(Session).where(
            Session.revoked == False,       # noqa: E712
            Session.expires_at > now,
        )
    )).scalar() or 0

    from ..queue_manager import queue
    from .. import chat as chat_mod

    ollama_ok = await chat_mod.check_model()

    return {
        "totals": {
            "users": total_users,
            "chats": total_chats,
            "messages": total_messages,
        },
        "activity": {
            "messages_24h": messages_24h,
            "messages_7d": messages_7d,
            "active_sessions": active_sessions,
        },
        "queue": queue.stats,
        "ollama": {"status": "ok" if ollama_ok else "error"},
    }


# ── Audit log ────────────────────────────────────────────────────────────────

@router.get("/audit")
async def get_audit(
    action: str | None = None,
    username: str | None = None,
    limit: int = 100,
    offset: int = 0,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    q = select(AuditLog).order_by(AuditLog.ts.desc())
    if action:
        q = q.where(AuditLog.action == action)
    if username:
        q = q.where(AuditLog.username == username)
    q = q.offset(offset).limit(min(limit, 500))
    result = await db.execute(q)
    rows = result.scalars().all()
    return {
        "logs": [
            {
                "id": r.id,
                "ts": r.ts.isoformat() if r.ts else None,
                "username": r.username,
                "ip": r.ip,
                "action": r.action,
                "detail": r.detail,
            }
            for r in rows
        ]
    }


# ── Sistem ayarları ───────────────────────────────────────────────────────────

class SettingsPatch(BaseModel):
    changes: dict


@router.get("/settings")
async def get_settings(admin: User = Depends(require_admin)):
    return {
        "settings": settings.current(),
        "types": {k: t.__name__ for k, t in settings.EDITABLE.items()},
        "defaults": settings.DEFAULTS,
        "restart_only": ["PORT", "JWT_SECRET", "OLLAMA_HOST"],
    }


@router.put("/settings")
async def update_settings(
    body: SettingsPatch,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    applied = settings.update(body.changes or {})
    if "MODEL_NAME" in applied:
        new_model = applied["MODEL_NAME"]
        from ..database import ModelCatalog
        await db.execute(update(ModelCatalog).values(is_default=False))
        await db.execute(
            update(ModelCatalog)
            .where(ModelCatalog.ollama_name == new_model)
            .values(is_default=True)
        )
        await db.commit()
    await audit("admin_settings_update", user_id=admin.id, username=admin.username,
                detail=str(list(applied.keys())))
    return {"applied": applied, "settings": settings.current()}



# ── Sistem Monitörü & Model Yönetimi ──────────────────────────────────────────
from .models import (
    SystemStats,
    SystemUnloadRequest,
    SystemReloadRequest,
    SystemActionResponse,
    admin_system_stats,
    admin_system_models,
    admin_system_unload,
    admin_system_reload,
)


@router.get("/system/stats", response_model=SystemStats)
async def admin_sys_stats(admin: User = Depends(require_admin)):
    return await admin_system_stats(admin=admin)


@router.get("/system/models")
async def admin_sys_models(admin: User = Depends(require_admin)):
    return await admin_system_models(admin=admin)


@router.post("/system/unload", response_model=SystemActionResponse)
async def admin_sys_unload(body: SystemUnloadRequest, admin: User = Depends(require_admin)):
    return await admin_system_unload(body=body, admin=admin)


@router.post("/system/reload", response_model=SystemActionResponse)
async def admin_sys_reload(body: SystemReloadRequest, admin: User = Depends(require_admin)):
    return await admin_system_reload(body=body, admin=admin)
