"""API v2 — Kisisel istem sablonlari (Prompt Library) + kisayol /slash komutlari."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth_v2 import current_user
from ..database import PromptTemplate, User, get_session

router = APIRouter(prefix="/api/v2/prompts", tags=["prompts"])

_SHORTCUT_RE = re.compile(r"^[a-zA-Z0-9çğıöşüÇĞİÖŞÜ_-]{1,32}$")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_shortcut(raw: Optional[str]) -> Optional[str]:
    if raw is None:
        return None
    val = raw.strip().lstrip("/").strip()
    if not val:
        return None
    if not _SHORTCUT_RE.match(val):
        raise HTTPException(
            status_code=422,
            detail="Kısayol yalnızca harf, rakam, '_' ve '-' içerebilir (1-32 karakter)",
        )
    return val


def _prompt_out(p: PromptTemplate) -> dict:
    return {
        "id": p.id,
        "title": p.title,
        "shortcut": p.shortcut,
        "content": p.content,
        "category": p.category,
        "is_system": bool(p.is_system),
        "pinned": bool(p.pinned),
        "use_count": int(p.use_count or 0),
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


class PromptCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    content: str = Field(min_length=1, max_length=16000)
    shortcut: Optional[str] = Field(default=None, max_length=34)
    category: Optional[str] = Field(default=None, max_length=48)
    is_system: bool = False
    pinned: bool = False


class PromptPatch(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    content: Optional[str] = Field(default=None, min_length=1, max_length=16000)
    shortcut: Optional[str] = Field(default=None, max_length=34)
    category: Optional[str] = Field(default=None, max_length=48)
    is_system: Optional[bool] = None
    pinned: Optional[bool] = None


async def _ensure_unique_shortcut(
    db: AsyncSession,
    user_id: int,
    shortcut: Optional[str],
    exclude_id: Optional[str] = None,
) -> None:
    if not shortcut:
        return
    stmt = select(PromptTemplate).where(
        PromptTemplate.user_id == user_id,
        func.lower(PromptTemplate.shortcut) == shortcut.lower(),
    )
    if exclude_id:
        stmt = stmt.where(PromptTemplate.id != exclude_id)
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail=f"'/{shortcut}' kısayolu zaten kullanılıyor")


async def _get_owned(prompt_id: str, user: User, db: AsyncSession) -> PromptTemplate:
    p = (await db.execute(
        select(PromptTemplate).where(PromptTemplate.id == prompt_id, PromptTemplate.user_id == user.id)
    )).scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="İstem şablonu bulunamadı")
    return p


@router.get("")
async def list_prompts(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    rows = (await db.execute(
        select(PromptTemplate)
        .where(PromptTemplate.user_id == user.id)
        .order_by(PromptTemplate.pinned.desc(), PromptTemplate.use_count.desc(), PromptTemplate.updated_at.desc())
    )).scalars().all()
    return {"prompts": [_prompt_out(p) for p in rows]}


@router.post("")
async def create_prompt(
    body: PromptCreate,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    shortcut = _normalize_shortcut(body.shortcut)
    await _ensure_unique_shortcut(db, user.id, shortcut)
    p = PromptTemplate(
        id=str(uuid.uuid4()),
        user_id=user.id,
        title=body.title.strip(),
        shortcut=shortcut,
        content=body.content.strip(),
        category=(body.category or "").strip() or None,
        is_system=body.is_system,
        pinned=body.pinned,
    )
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return _prompt_out(p)


@router.patch("/{prompt_id}")
async def update_prompt(
    prompt_id: str,
    body: PromptPatch,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    p = await _get_owned(prompt_id, user, db)
    if body.title is not None:
        p.title = body.title.strip()
    if body.content is not None:
        p.content = body.content.strip()
    if "shortcut" in body.model_fields_set:
        sc = _normalize_shortcut(body.shortcut)
        await _ensure_unique_shortcut(db, user.id, sc, exclude_id=p.id)
        p.shortcut = sc
    if "category" in body.model_fields_set:
        p.category = (body.category or "").strip() or None
    if body.is_system is not None:
        p.is_system = body.is_system
    if body.pinned is not None:
        p.pinned = body.pinned
    p.updated_at = _now()
    await db.commit()
    await db.refresh(p)
    return _prompt_out(p)


@router.delete("/{prompt_id}")
async def delete_prompt(
    prompt_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    p = await _get_owned(prompt_id, user, db)
    await db.delete(p)
    await db.commit()
    return {"deleted": True}


@router.post("/{prompt_id}/use")
async def mark_prompt_used(
    prompt_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    p = await _get_owned(prompt_id, user, db)
    p.use_count = int(p.use_count or 0) + 1
    p.updated_at = _now()
    await db.commit()
    await db.refresh(p)
    return _prompt_out(p)
