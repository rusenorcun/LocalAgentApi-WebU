"""API v2 — Auth router: login, refresh, logout, me."""

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth_v2, config
from ..security import limiter
from ..services.text_utils import valid_username
from ..auth_v2 import (
    COOKIE_KWARGS, REFRESH_COOKIE, clear_refresh_cookie,
    current_user, get_refresh_cookie, set_refresh_cookie,
)
from ..database import User, get_session
from ..safety.permissions import can_generate, can_nsfw, features

router = APIRouter(prefix="/api/v2/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    """Gerçek istemci IP'si — XFF'e yalnız güvenilir proxy'den gelirse güvenilir
    (bkz. security.client_ip). İstemcinin sahte XFF'i audit/kilitlemeyi zehirleyemez."""
    from ..security import client_ip
    return client_ip(request)


# ── Şemalar ───────────────────────────────────────────────────────────────────

class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=8, max_length=256)


class RegisterBody(Credentials):
    pass


class PreferencesPatch(BaseModel):
    theme: str | None = Field(default=None, pattern="^(light|dark|system)$")
    lang: str | None = Field(default=None, pattern="^(tr|en)$")
    default_model: str | None = Field(default=None, max_length=120)
    persona: str | None = Field(default=None, max_length=8000)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=8, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


# ── Endpointler ───────────────────────────────────────────────────────────────

@router.post("/register")
@limiter.limit("30/minute")
async def register(
    request: Request,
    body: RegisterBody,
    db: AsyncSession = Depends(get_session),
):
    if not config.ALLOW_REGISTRATION:
        raise HTTPException(status_code=403, detail="Kayıt kapalı")
    if not valid_username(body.username):
        raise HTTPException(status_code=400, detail="Geçersiz kullanıcı adı (3-32, harf/rakam/._-)")
    result = await db.execute(select(User).where(User.username == body.username))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Kullanıcı adı alınmış")

    # İlk kullanıcı otomatik admin
    from sqlalchemy import func
    count_result = await db.execute(select(func.count()).select_from(User))
    is_first = (count_result.scalar() or 0) == 0

    user = User(
        username=body.username,
        pass_hash=auth_v2.hash_password(body.password),
        role="admin" if is_first else "user",
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    ip = _client_ip(request)
    access = auth_v2.create_access_token(user.username, user.role)
    refresh_raw = auth_v2.generate_refresh_token()
    from ..database import Session as DbSession
    from datetime import timezone, timedelta
    from datetime import datetime
    db.add(DbSession(
        user_id=user.id,
        refresh_hash=auth_v2._hash_token(refresh_raw),
        ip=ip,
        user_agent=request.headers.get("User-Agent", ""),
        expires_at=datetime.now(timezone.utc) + timedelta(days=auth_v2.REFRESH_TTL_DAYS),
    ))
    await db.commit()
    await auth_v2.audit("register", user_id=user.id, username=user.username, ip=ip)

    resp = JSONResponse({
        "access_token": access,
        "username": user.username,
        "role": user.role,
        "theme": user.theme_pref,
        "lang": user.lang_pref or "tr",
    })
    set_refresh_cookie(resp, refresh_raw)
    return resp


@router.post("/login")
@limiter.limit("30/minute")
async def login(
    request: Request,
    body: Credentials,
    db: AsyncSession = Depends(get_session),
):
    ip = _client_ip(request)
    ua = request.headers.get("User-Agent", "")
    access, refresh_raw = await auth_v2.login(body.username, body.password, ip, ua, db)

    # Kullanıcı bilgilerini al
    result = await db.execute(select(User).where(User.username == body.username))
    user = result.scalar_one()

    resp = JSONResponse({
        "access_token": access,
        "username": user.username,
        "role": user.role,
        "theme": user.theme_pref,
        "lang": user.lang_pref or "tr",
    })
    set_refresh_cookie(resp, refresh_raw)
    return resp


@router.post("/refresh")
async def refresh(
    request: Request,
    refresh_token: str | None = Depends(get_refresh_cookie),
    db: AsyncSession = Depends(get_session),
):
    if not refresh_token:
        raise HTTPException(status_code=401, detail="Refresh token yok")
    ip = _client_ip(request)
    ua = request.headers.get("User-Agent", "")
    access, new_refresh = await auth_v2.refresh_tokens(refresh_token, ip, ua, db)

    # Kullanıcı bilgilerini al
    payload = auth_v2.decode_access_token(access)
    result = await db.execute(select(User).where(User.username == payload["sub"]))
    user = result.scalar_one()

    resp = JSONResponse({
        "access_token": access,
        "username": user.username,
        "role": user.role,
        "theme": user.theme_pref,
        "lang": user.lang_pref or "tr",
    })
    set_refresh_cookie(resp, new_refresh)
    return resp


@router.post("/logout")
async def logout(
    request: Request,
    refresh_token: str | None = Depends(get_refresh_cookie),
    db: AsyncSession = Depends(get_session),
):
    username = ""
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            try:
                payload = auth_v2.decode_access_token(token)
                username = payload.get("sub") or ""
            except Exception:
                pass
    if refresh_token:
        await auth_v2.logout(refresh_token, db, _client_ip(request), username)
    resp = JSONResponse({"logged_out": True})
    clear_refresh_cookie(resp)
    return resp


@router.get("/me")
async def me(user: User = Depends(current_user)):
    return {
        "username": user.username,
        "role": user.role,
        "theme": user.theme_pref,
        "lang": user.lang_pref or "tr",
        "default_model": user.default_model,
        "persona": user.persona or "",
        "can_generate_images": can_generate(user),
        "can_nsfw_images": can_nsfw(user),
        "features": features(user),
    }


@router.patch("/me/password")
async def change_password(
    request: Request,
    body: PasswordChange,
    refresh_token: str | None = Depends(get_refresh_cookie),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    if not auth_v2.verify_password(body.current_password, user.pass_hash):
        raise HTTPException(status_code=403, detail="Mevcut şifre hatalı")
    user.pass_hash = auth_v2.hash_password(body.new_password)
    from ..database import Session as DbSession
    stmt = update(DbSession).where(
        DbSession.user_id == user.id,
        DbSession.revoked == False,  # noqa: E712
    )
    if refresh_token:
        stmt = stmt.where(DbSession.refresh_hash != auth_v2._hash_token(refresh_token))
    await db.execute(stmt.values(revoked=True))
    await db.commit()
    await auth_v2.audit("password_changed", user_id=user.id, username=user.username, ip=_client_ip(request))
    return {"success": True}


@router.patch("/me/preferences")
async def update_preferences(
    body: PreferencesPatch,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    if body.theme is not None:
        user.theme_pref = body.theme
    if body.lang is not None:
        user.lang_pref = body.lang
    if body.default_model is not None:
        user.default_model = body.default_model
    if body.persona is not None:
        user.persona = body.persona.strip() or None
    await db.commit()
    return {"theme": user.theme_pref, "lang": user.lang_pref, "default_model": user.default_model}


@router.get("/me/export")
async def export_my_data(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Kullanıcının kendi sohbet, proje, istem şablonu ve özetlerini JSON olarak dışa aktarır (parola/oturum/anahtar hariç)."""
    import json
    from datetime import datetime, timezone
    from ..database import (
        Chat, ChatSummarySnapshot, Document, Message,
        Project, ProjectChat, ProjectDocument, PromptTemplate,
    )
    from .chats import _active_path

    projects = (await db.execute(
        select(Project).where(Project.user_id == user.id).order_by(Project.created_at.desc())
    )).scalars().all()
    proj_chats = (await db.execute(
        select(ProjectChat).join(Project, Project.id == ProjectChat.project_id).where(Project.user_id == user.id)
    )).scalars().all()
    proj_docs = (await db.execute(
        select(ProjectDocument, Document.name)
        .join(Project, Project.id == ProjectDocument.project_id)
        .join(Document, Document.id == ProjectDocument.document_id)
        .where(Project.user_id == user.id)
    )).all()
    prompts = (await db.execute(
        select(PromptTemplate).where(PromptTemplate.user_id == user.id).order_by(PromptTemplate.created_at.desc())
    )).scalars().all()
    chats = (await db.execute(
        select(Chat).where(Chat.user_id == user.id).order_by(Chat.updated_at.desc())
    )).scalars().all()
    summaries = (await db.execute(
        select(ChatSummarySnapshot).where(ChatSummarySnapshot.user_id == user.id).order_by(ChatSummarySnapshot.created_at.desc())
    )).scalars().all()

    chat_ids = [c.id for c in chats]
    msgs_by_chat: dict[str, list[Message]] = {}
    if chat_ids:
        all_msgs = (await db.execute(
            select(Message).where(Message.chat_id.in_(chat_ids)).order_by(Message.id)
        )).scalars().all()
        for m in all_msgs:
            msgs_by_chat.setdefault(m.chat_id, []).append(m)

    proj_chat_map: dict[str, list[str]] = {}
    for pc in proj_chats:
        proj_chat_map.setdefault(pc.project_id, []).append(pc.chat_id)
    proj_doc_map: dict[str, list[str]] = {}
    for pd, dname in proj_docs:
        proj_doc_map.setdefault(pd.project_id, []).append(dname)

    payload = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "app": "LocalAgent",
        "version": 1,
        "profile": {
            "username": user.username,
            "role": user.role,
            "theme": user.theme_pref,
            "lang": user.lang_pref or "tr",
            "default_model": user.default_model,
            "persona": user.persona or "",
        },
        "projects": [
            {
                "id": p.id,
                "name": p.name,
                "description": p.description,
                "system_prompt": p.system_prompt or "",
                "color": p.color,
                "chat_ids": proj_chat_map.get(p.id, []),
                "documents": proj_doc_map.get(p.id, []),
                "created_at": p.created_at.isoformat() if p.created_at else None,
            }
            for p in projects
        ],
        "prompts": [
            {
                "id": pr.id,
                "title": pr.title,
                "shortcut": pr.shortcut,
                "content": pr.content,
                "category": pr.category,
                "is_system": bool(pr.is_system),
                "pinned": bool(pr.pinned),
                "use_count": int(pr.use_count or 0),
                "created_at": pr.created_at.isoformat() if pr.created_at else None,
            }
            for pr in prompts
        ],
        "chats": [
            {
                "id": c.id,
                "title": c.title,
                "model": c.model,
                "pinned": bool(c.pinned),
                "system_prompt": c.system_prompt or "",
                "summary": c.summary or "",
                "token_count": c.token_count,
                "created_at": c.created_at.isoformat() if c.created_at else None,
                "updated_at": c.updated_at.isoformat() if c.updated_at else None,
                "messages": [
                    {
                        "id": m.id,
                        "role": m.role,
                        "content": m.content,
                        "thinking": m.thinking,
                        "sources": json.loads(m.sources_json) if m.sources_json else [],
                        "model": m.model,
                        "tokens": m.tokens,
                        "bookmarked": bool(getattr(m, "bookmarked", False)),
                        "eval_ms": getattr(m, "eval_ms", None),
                        "ts": m.created_at.isoformat() if m.created_at else None,
                    }
                    for m in _active_path(msgs_by_chat.get(c.id, []))
                    if not getattr(m, "hidden", False)
                ],
            }
            for c in chats
        ],
        "summaries": [
            {
                "id": s.id,
                "title": s.title,
                "source_chat_ids": json.loads(s.source_chat_ids) if s.source_chat_ids else [],
                "summary_text": s.summary_text,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in summaries
        ],
    }

    safe_user = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in user.username)
    return JSONResponse(
        content=payload,
        headers={
            "Content-Disposition": f'attachment; filename="localagent-backup-{safe_user}.json"'
        },
    )
