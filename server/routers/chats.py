"""API v2 — Sohbet CRUD + SSE streaming + dosya yükleme.

NOT: `from __future__ import annotations` KULLANMA — slowapi sarmalı
endpoint'lerde FastAPI UploadFile tipini çözemiyor (bkz. rag.py notu).
"""
import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Body, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, func, or_, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import chat, config, database, files
from ..services import pending_files
from ..auth_v2 import current_user
from ..database import Chat, Message, Project, ProjectChat, User, get_session
from ..queue_manager import queue
from ..security import limiter
# Router'dan ayiklanan tek-sorumluluklu yardimcilar (okunabilirlik icin):
from ..services.text_utils import sse as _sse, estimate_tokens as _estimate_tokens
from ..services.compaction import apply_compaction_db as _apply_compaction_db
from ..services.compaction import reset_summary as _reset_summary
from ..services.compaction import valid_cursor as _valid_cursor
from ..services.rag_context import build_project_rag_context as _build_project_rag_context

router = APIRouter(prefix="/api/v2/chats", tags=["chats"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── Şemalar ───────────────────────────────────────────────────────────────────

class NewChat(BaseModel):
    title: str = Field(default="Yeni sohbet", max_length=120)
    model: Optional[str] = Field(default=None, max_length=120)
    project_id: Optional[str] = Field(default=None, max_length=36)


class ForkIn(BaseModel):
    message_id: int


class BookmarkIn(BaseModel):
    bookmarked: Optional[bool] = None


class ChatPatch(BaseModel):
    title: Optional[str] = Field(default=None, max_length=120)
    model: Optional[str] = Field(default=None, max_length=120)
    pinned: Optional[bool] = None
    system_prompt: Optional[str] = Field(default=None, max_length=8000)


class MessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=32000)
    override_model: Optional[str] = None
    web_search: bool = False
    edit_message_id: Optional[int] = None  # dal: bu mesajin kardesi olarak ekle
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    top_p: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    num_predict: Optional[int] = Field(default=None, ge=64, le=16384)
    num_ctx: Optional[int] = Field(default=None, ge=1024, le=131072)


# ── Yardımcılar ──────────────────────────────────────────────────────────────

def _chat_to_dict(c: Chat, messages: list[Message] | None = None) -> dict:
    """messages None ise yalnız özet döner. ASYNC NOT: c.messages ilişkisine
    dokunma — lazy-load async oturumda MissingGreenlet hatası fırlatır."""
    d = {
        "id": c.id,
        "title": c.title,
        "model": c.model or config.MODEL_NAME,
        "pinned": c.pinned,
        "token_count": c.token_count,
        "summarized_count": c.summarized_count,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    }
    if messages is not None:
        _path = _active_path(messages)
        _ch = _children_map(messages)
        _items = []
        for _m in _path:
            if getattr(_m, "hidden", False):
                continue
            _sibs = _ch.get(_m.parent_id, [])
            _md = _msg_to_dict(_m)
            _md["parent_id"] = _m.parent_id
            _md["branch_index"] = (_sibs.index(_m) + 1) if _m in _sibs else 1
            _md["branch_count"] = len(_sibs)
            _md["siblings"] = [x.id for x in _sibs]
            _items.append(_md)
        d["messages"] = _items
        d["summary"] = c.summary or ""
        d["system_prompt"] = c.system_prompt or ""
        d["max_tokens"] = config.MAX_CHAT_TOKENS
    return d


def _active_path(msgs: list) -> list:
    """Dallanma agacinda aktif yolu (kok->yaprak) yurur.
    active=kardesler arasinda secili; her dugumde aktif cocuga inilir."""
    children: dict = {}
    for m in msgs:
        children.setdefault(m.parent_id, []).append(m)
    for k in children:
        children[k].sort(key=lambda x: x.id)
    def pick(sibs):
        if not sibs:
            return None
        act = [x for x in sibs if x.active]
        return act[-1] if act else sibs[-1]
    path, seen = [], set()
    cur = pick(children.get(None, []))
    while cur is not None and cur.id not in seen:
        seen.add(cur.id)
        path.append(cur)
        cur = pick(children.get(cur.id, []))
    return path


def _children_map(msgs: list) -> dict:
    ch: dict = {}
    for m in msgs:
        ch.setdefault(m.parent_id, []).append(m)
    for k in ch:
        ch[k].sort(key=lambda x: x.id)
    return ch


def _msg_to_dict(m: Message) -> dict:
    return {
        "id": m.id,
        "role": m.role,
        "content": m.content,
        "tokens": m.tokens,
        "model": m.model,
        "attachments": m.attachments(),
        "sources": (json.loads(m.sources_json) if m.sources_json else []),
        "thinking": m.thinking or None,
        "bookmarked": bool(getattr(m, "bookmarked", False)),
        "eval_ms": getattr(m, "eval_ms", None),
        "ts": m.created_at.isoformat() if m.created_at else None,
    }


# NOT: _sse / _estimate_tokens / _apply_compaction_db / _build_project_rag_context
# artik server/services/ altinda; yukarida import-alias ile baglandi.


# ── CRUD ──────────────────────────────────────────────────────────────────────

@router.get("")
async def list_chats(
    project_id: Optional[str] = None,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    stmt = select(Chat).where(Chat.user_id == user.id)
    if project_id:
        stmt = (
            stmt.join(ProjectChat, ProjectChat.chat_id == Chat.id)
            .where(ProjectChat.project_id == project_id)
        )
    stmt = stmt.order_by(Chat.pinned.desc(), Chat.updated_at.desc())
    result = await db.execute(stmt)
    chats = result.scalars().all()
    chat_ids = [c.id for c in chats]
    proj_map: dict[str, list[str]] = {}
    if chat_ids:
        pc_rows = (await db.execute(
            select(ProjectChat.chat_id, ProjectChat.project_id)
            .where(ProjectChat.chat_id.in_(chat_ids))
        )).all()
        for cid, pid in pc_rows:
            proj_map.setdefault(cid, []).append(pid)
    out = []
    for c in chats:
        d = _chat_to_dict(c)
        d["project_ids"] = proj_map.get(c.id, [])
        out.append(d)
    return {"chats": out}


@router.post("")
async def create_chat(
    body: NewChat,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    count_result = await db.execute(
        select(func.count()).select_from(Chat).where(Chat.user_id == user.id)
    )
    if (count_result.scalar() or 0) >= config.MAX_CHATS_PER_USER:
        raise HTTPException(status_code=400, detail="Maksimum sohbet sayısına ulaşıldı")

    if body.project_id:
        proj_ok = (await db.execute(
            select(Project.id).where(Project.id == body.project_id, Project.user_id == user.id)
        )).scalar_one_or_none()
        if not proj_ok:
            raise HTTPException(status_code=404, detail="Proje bulunamadı")

    c = Chat(
        id=str(uuid.uuid4()),
        user_id=user.id,
        title=body.title[:120],
        model=body.model or user.default_model or config.MODEL_NAME,
    )
    db.add(c)
    await db.flush()
    if body.project_id:
        db.add(ProjectChat(project_id=body.project_id, chat_id=c.id))
    await db.commit()
    await db.refresh(c)
    d = _chat_to_dict(c)
    d["project_ids"] = [body.project_id] if body.project_id else []
    return d


# ÖNEMLİ: /search, /{chat_id}'den ÖNCE tanımlanmalı; yoksa "search"
# bir chat_id olarak eşleşir ve arama ucu asla çalışmaz.
@router.get("/search")
async def search_chats(
    q: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    if len(q) < 2:
        raise HTTPException(status_code=400, detail="En az 2 karakter")
    # FTS5 sorgusunu escape et (M3): ham girdideki ", *, AND, ( gibi FTS
    # operatörleri sözdizimi hatası/beklenmedik davranış yaratır. Her kelime
    # çift tırnağa alınır ve önek araması (*) eklenir.
    words = [w.replace('"', '""') for w in q.split() if w.strip()]
    if not words:
        return {"results": []}
    fts_q = " ".join(f'"{w}"*' for w in words)

    # G5: gizli bağlam mesajları (web_context/tool_result/RAG/sistem özeti)
    # FTS'te indeksli — sonuçlardan filtrelenmezse kullanıcıya iç bağlam sızar.
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError
    try:
        result = await db.execute(
            text("""
                SELECT m.chat_id, m.content, m.created_at, m.id
                FROM messages_fts fts
                JOIN messages m ON m.id = fts.rowid
                JOIN chats c ON c.id = m.chat_id
                WHERE c.user_id = :uid
                  AND m.hidden = 0
                  AND m.role IN ('user', 'assistant')
                  AND messages_fts MATCH :q
                ORDER BY rank
                LIMIT 30
            """),
            {"uid": user.id, "q": fts_q},
        )
        rows = result.fetchall()
    except OperationalError:
        # FTS sözdizimi yine de patlarsa 500 yerine boş sonuç
        return {"results": []}
    return {"results": [
        {"chat_id": r[0], "snippet": r[1][:200], "ts": str(r[2]), "message_id": r[3]}
        for r in rows
    ]}


@router.get("/bookmarks")
async def list_bookmarks(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    rows = (await db.execute(
        select(Message, Chat.title)
        .join(Chat, Chat.id == Message.chat_id)
        .where(
            Chat.user_id == user.id,
            Message.bookmarked == True,  # noqa: E712
            Message.hidden == False,     # noqa: E712
        )
        .order_by(Message.created_at.desc())
        .limit(100)
    )).all()
    return {
        "bookmarks": [
            {
                "message_id": m.id,
                "chat_id": m.chat_id,
                "chat_title": title,
                "role": m.role,
                "content": m.content,
                "model": m.model,
                "ts": m.created_at.isoformat() if m.created_at else None,
            }
            for m, title in rows
        ]
    }


@router.get("/{chat_id}/live")
async def chat_live(
    chat_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Devam eden üretimin canlı anlık görüntüsü (yeniden giriş senaryosu).

    Kullanıcı üretim sürerken sohbetten çıkıp geri döndüğünde frontend bu ucu
    yoklar; dönen {status, text, thinking, tools...} alanları mevcut akış
    arayüzüne sentetik SSE olayları olarak beslenir. Üretim yoksa
    {"active": false} döner.
    """
    result = await db.execute(
        select(Chat.id).where(Chat.id == chat_id, Chat.user_id == user.id)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")

    from ..services import live_state
    return live_state.snapshot(chat_id)


@router.get("/{chat_id}")
async def get_chat(
    chat_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    result = await db.execute(
        select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id)
    )
    c = result.scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")
    # Mesajları ayrı sorguyla yükle (ilişkiye atama YOK — async lazy-load patlar)
    msgs_result = await db.execute(
        select(Message).where(Message.chat_id == chat_id).order_by(Message.created_at)
    )
    out = _chat_to_dict(c, messages=list(msgs_result.scalars().all()))
    proj_rows = (await db.execute(
        select(Project)
        .join(ProjectChat, ProjectChat.project_id == Project.id)
        .where(ProjectChat.chat_id == chat_id, Project.user_id == user.id)
    )).scalars().all()
    out["projects"] = [
        {
            "id": p.id,
            "name": p.name,
            "color": p.color,
            "system_prompt": p.system_prompt or "",
        }
        for p in proj_rows
    ]
    out["project_ids"] = [p.id for p in proj_rows]
    return out


@router.patch("/{chat_id}")
async def patch_chat(
    chat_id: str,
    body: ChatPatch,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    result = await db.execute(
        select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id)
    )
    c = result.scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")
    if body.title is not None:
        c.title = body.title[:120]
    if body.model is not None:
        c.model = body.model
    if body.pinned is not None:
        c.pinned = body.pinned
    if body.system_prompt is not None:
        c.system_prompt = body.system_prompt.strip() or None
    c.updated_at = _now()
    await db.commit()
    return _chat_to_dict(c)


@router.delete("/{chat_id}")
async def delete_chat(
    chat_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    result = await db.execute(
        select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id)
    )
    c = result.scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")
    await db.delete(c)
    await db.commit()
    # Dangling dosya temizligi: bu sohbete yuklenen dosya/gorseller diskten silinir.
    try:
        import os as _os, shutil as _shutil
        _dir = _os.path.join(str(config.USERS_DIR), user.username, "files", chat_id)
        _shutil.rmtree(_dir, ignore_errors=True)
    except Exception:
        pass
    return {"deleted": True}

@router.post("/batch-summarize")
async def batch_summarize(
    chat_ids: list[str] = Body(..., embed=True),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session)
):
    import uuid
    import json
    # NOT: _estimate_tokens chat.py'de YOK; router'ın kendi modül seviyesindeki
    # _estimate_tokens'ı kullanılır. Buradan yalnızca _generate import edilir.
    from ..chat import _generate, OllamaError
    from ..config import MODEL_NAME

    if not chat_ids:
        raise HTTPException(status_code=400, detail="Sohbet ID listesi boş")

    res = await db.execute(select(Chat).where(Chat.id.in_(chat_ids), Chat.user_id == user.id))
    chats = res.scalars().all()
    if len(chats) != len(chat_ids):
        raise HTTPException(status_code=404, detail="Bazı sohbetler bulunamadı")

    # Her sohbetin özetini topla (özet varsa onu, yoksa son mesajları)
    texts = []
    for c in chats:
        t = (c.summary or "").strip()
        if not t:
            m_res = await db.execute(
                select(Message)
                .where(Message.chat_id == c.id, Message.role.in_(["user", "assistant"]))
                .order_by(Message.created_at.desc())
                .limit(8)
            )
            msgs = list(m_res.scalars().all())
            t = "\n".join(f"{m.role}: {m.content[:400]}" for m in reversed(msgs))
        texts.append(f"### Sohbet: {c.title}\n{t}")

    combined = "\n\n---\n\n".join(texts)
    # Aşırı uzun girdiyi kırp (özetleme num_ctx'ine sığsın)
    MAX_COMBINED = 12000
    if len(combined) > MAX_COMBINED:
        combined = combined[:MAX_COMBINED] + "\n\n[... kırpıldı ...]"

    prompt = (
        "Aşağıda bir veya birden fazla sohbetin özetleri ya da son mesajları var. "
        "Bunları kapsayan; ana konuları, alınan kararları ve önemli ayrıntıları "
        "koruyan tek ve tutarlı bir özet yaz. Başlık ekleme, sadece özet metnini ver.\n\n"
        f"SOHBETLER:\n{combined}"
    )

    try:
        model_name = config.SUMMARY_MODEL or user.default_model or MODEL_NAME
        async with queue.slot():
            ai_content = await _generate(
                messages=[{"role": "user", "content": prompt}],
                num_ctx=config.HELPER_NUM_CTX,
                model=model_name,
            )
    except OllamaError as e:
        raise HTTPException(status_code=502, detail=f"Özetleme modeli hatası: {e}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Özetleme hatası: {e}")

    ai_content = (ai_content or "").strip()
    if not ai_content:
        raise HTTPException(status_code=502, detail="Özet üretilemedi (model boş yanıt döndürdü)")

    if len(chats) == 1:
        title = f"{chats[0].title} Özeti"
    else:
        from datetime import datetime
        dt_str = datetime.now().strftime("%d.%m.%Y %H:%M")
        title = f"{dt_str} Özeti"
    
    from ..database import ChatSummarySnapshot
    snap = ChatSummarySnapshot(
        id=str(uuid.uuid4()),
        user_id=user.id,
        title=title,
        source_chat_ids=json.dumps(chat_ids),
        summary_text=ai_content
    )
    db.add(snap)
    await db.commit()
    
    return {
        "id": snap.id,
        "title": snap.title,
        "summary_text": snap.summary_text,
        "source_chat_ids": snap.source_chat_ids,
        "created_at": snap.created_at
    }

@router.post("/{chat_id}/inject-summary")
async def inject_summary(
    chat_id: str,
    summary_id: str = Body(..., embed=True),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session)
):
    from ..database import ChatSummarySnapshot
    # Sohbet
    c_res = await db.execute(select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id))
    c = c_res.scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")
        
    # Özet
    s_res = await db.execute(select(ChatSummarySnapshot).where(ChatSummarySnapshot.id == summary_id, ChatSummarySnapshot.user_id == user.id))
    s = s_res.scalar_one_or_none()
    if not s:
        raise HTTPException(status_code=404, detail="Özet bulunamadı")
        
    pending_files.set(user.username, chat_id, {
        "name": s.title + ".txt",
        "text": s.summary_text,
        "num_images": 0,
        "image_paths": []
    })
    
    return {"name": s.title + ".txt", "num_images": 0}

@router.post("/{chat_id}/inject-document")
async def inject_document(
    chat_id: str,
    document_id: int = Body(..., embed=True),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session)
):
    from ..database import Document, Chunk
    from .. import config
    
    # Sohbet
    c_res = await db.execute(select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id))
    if not c_res.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")
        
    d_res = await db.execute(select(Document).where(Document.id == document_id, Document.user_id == user.id))
    doc = d_res.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Belge bulunamadı")
        
    # Chunk'lardan text'i birleştir
    ch_res = await db.execute(select(Chunk).where(Chunk.document_id == doc.id).order_by(Chunk.seq))
    chunks = ch_res.scalars().all()
    text = "\n\n".join(c.text for c in chunks)
    
    pending_files.set(user.username, chat_id, {
        "name": doc.name,
        "text": text[:config.MAX_FILE_TEXT_CHARS],
        "num_images": 0,
        "image_paths": []
    })
    
    return {"name": doc.name, "num_images": 0}


# ── Mesaj streaming ───────────────────────────────────────────────────────────

@router.post("/{chat_id}/messages")
async def send_message(
    chat_id: str,
    body: MessageIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Kullanıcı mesajını işleyip yanıtı SSE ile token token akıtır.

    Akış (event_stream içinde, sırasıyla):
      1) Kompaktlama  — pencereye sığmayan eski mesajları özete katla (TEMİZ geçmiş üzerinde).
      2) Web araması  — SADE hat: tool destekli modelde arama kararı + sorguyu
                        ana model verir; desteksiz modelde buton açıksa kullanıcı
                        metniyle doğrudan DuckDuckGo araması yapıp bağlama ekler.
                        Ara/küçük model çağrısı YOK (GPU takası yok).
      3) Proje RAG    — sohbet bir projeye bağlıysa ilgili belge kesitlerini bağlama ekle.
      4) Üretim       — seçili model yanıtı üretir.

    Yayınlanan SSE olayları: start · status · delta · compacted · done · error.
    Web/RAG bağlamı GEÇİCİDİR (DB'ye yazılmaz); yalnız o turun penceresine eklenir.
    """
    # Sohbet sahiplik kontrolü (başkasının sohbetine erişim engellenir).
    result = await db.execute(
        select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id)
    )
    c = result.scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")

    content = body.content.strip()
    if not content:
        raise HTTPException(status_code=400, detail="Boş mesaj")

    use_web = False
    web_query = ""
    if body.web_search:
        use_web = True
        web_query = content
    elif content.lower().startswith("@web "):
        use_web = True
        web_query = content[5:].strip()

    if c.token_count + _estimate_tokens(content) > config.MAX_CHAT_TOKENS:
        raise HTTPException(status_code=409, detail="Token limiti doldu. Yeni sohbet açın.")

    # Bekleyen ek (eski storage'dan alınıyor — geçiş dönemi)
    msgs_result = await db.execute(
        select(Message).where(Message.chat_id == chat_id).order_by(Message.created_at)
    )
    all_messages = list(msgs_result.scalars().all())
    # Ilk gercek tur mu? (otomatik baslik icin)
    is_first_turn = not any(m.role in ("user", "assistant") for m in all_messages)

    model_to_use = body.override_model or c.model or config.MODEL_NAME

    # ── Pending attachment (yukleme aninda birakilan ek) ───────────────────
    pending = None
    attachments = None
    images = None
    try:
        pending = pending_files.get(user.username, chat_id)
    except Exception:
        pass

    edit_source_path = None
    if pending:
        edit_source_path = pending.get("edit_source_path") or None
        attachments = [{
            "name": pending.get("name", "dosya"),
            "text": pending.get("text", ""),
            "num_images": pending.get("num_images", 0),
        }]
        if edit_source_path:
            # Yol DB'ye yazilmaz; yalniz modele "duzenlenebilir fotograf" ipucu.
            attachments[0]["edit_source"] = True
        if config.ENABLE_IMAGE_ANALYSIS:
            # Senkron disk I/O + base64 encode event loop'u bloklamasın
            # (bloklarsa o anda akan TÜM SSE stream'leri donar).
            images = await asyncio.to_thread(
                files.load_images_b64, pending.get("image_paths", [])
            )

    # ── Dallanma: yeni kullanıcı mesajının ebeveyni ──
    # Normalde aktif yolun yaprağına bağlanır. edit_message_id verilirse düzenlenen
    # mesajın KARDEŞİ olarak eklenir → eski dal SİLİNMEZ, pasifleşir (veri kaybı yok).
    parent_for_new = None
    if body.edit_message_id is not None:
        edited = next((m for m in all_messages if m.id == body.edit_message_id), None)
        if edited is not None:
            parent_for_new = edited.parent_id
            _cond = (Message.parent_id.is_(None) if parent_for_new is None
                     else Message.parent_id == parent_for_new)
            await db.execute(update(Message).where(Message.chat_id == chat_id, _cond).values(active=False))
    else:
        _ap0 = _active_path(all_messages)
        parent_for_new = _ap0[-1].id if _ap0 else None

    # Kullanıcı mesajını kaydet (dal düğümü)
    user_msg = Message(
        chat_id=chat_id,
        role="user",
        content=content,
        tokens=_estimate_tokens(content),
        attachments_json=json.dumps(attachments) if attachments else None,
        parent_id=parent_for_new,
        active=True,
    )
    db.add(user_msg)
    c.token_count = c.token_count + user_msg.tokens
    if c.title in (None, "", "Yeni sohbet"):
        c.title = (content.strip().splitlines() or ["Yeni sohbet"])[0][:60]
    c.updated_at = _now()
    await db.commit()
    await db.refresh(user_msg)

    if pending:
        try:
            pending_files.clear(user.username, chat_id)
        except Exception:
            pass

    # ── Üretim penceresi = AKTİF YOL (yeni kullanıcı mesajı dahil) ──
    # Dallanma sonrası modele yalnız seçili dal gider; pasif dallar saklı kalır.
    _rq = await db.execute(
        select(Message).where(Message.chat_id == chat_id).order_by(Message.id)
    )
    all_messages = _active_path(list(_rq.scalars().all()))
    if body.edit_message_id is not None:
        c.token_count = sum(
            m.tokens or 0 for m in all_messages if not getattr(m, "hidden", False)
        )
        await db.commit()
    _summary, _sc = _valid_cursor(c, len(all_messages))
    chat_dict = {
        "id": c.id,
        "model": model_to_use,
        "title": c.title,
        "token_count": c.token_count,
        "max_tokens": config.MAX_CHAT_TOKENS,
        "summary": _summary,
        "summarized_count": _sc,
        "messages": [
            {
                "role": m.role,
                "content": m.content,
                "tokens": m.tokens,
                "attachments": m.attachments(),
            }
            for m in all_messages
        ],
    }

    # Kompaktlama için TEMİZ geçmiş: RAG/web bağlamı OLMADAN, yeni kullanıcı mesajı
    # dahil. Bu listenin index uzayı `all_messages` ile birebir hizalı olduğundan
    # _apply_compaction_db doğru mesajları siler (eski hata: RAG sistem mesajı +
    # kullanıcı mesajı eklenmiş chat_dict üzerinde özetleme → index kayması).
    compaction_history = {
        "summary": chat_dict["summary"],
        "summarized_count": _sc,
        "messages": [dict(m) for m in chat_dict["messages"]],
    }

    # Üretim parametreleri — background task'a geçilmeden önce toplanır
    gen_options: dict = {}
    if body.temperature is not None:
        gen_options["temperature"] = body.temperature
    if body.top_p is not None:
        gen_options["top_p"] = body.top_p
    if body.num_predict is not None:
        gen_options["num_predict"] = body.num_predict
    if body.num_ctx is not None:
        gen_options["num_ctx"] = body.num_ctx

    async def event_stream():
        """SSE generatörü: background_task'tan gelen olayları istemciye iletir.

        Kullanıcı bağlantıyı keserse (GeneratorExit / CancelledError) generatör
        durur; arka plan görevi DB'ye yazmaya devam eder.
        """
        from ..services.background_task import run_generation

        _eq: asyncio.Queue = asyncio.Queue()

        # Görev event loop'ta bağımsız çalışır — SSE kapanınca iptal EDİLMEZ
        asyncio.create_task(run_generation(
            _eq,
            chat_id=chat_id,
            user_msg_id=user_msg.id,
            model_to_use=model_to_use,
            content=content,
            user_persona=getattr(user, "persona", None),
            use_web=use_web,
            web_query=web_query,
            images=images,
            edit_source_path=edit_source_path,
            gen_options=gen_options,
            is_first_turn=is_first_turn,
            compaction_history=compaction_history,
            chat_snapshot=chat_dict,
        ))

        try:
            while True:
                ev = await _eq.get()
                if ev is None:          # sentinel — görev tamamlandı
                    break
                # compacted olayı gelince frontend için ek status da gönder
                if ev.get("type") == "compacted":
                    yield _sse({"type": "status", "status": "summarizing",
                                "message": "Geçmiş özetlendi"})
                yield _sse(ev)
        except (GeneratorExit, asyncio.CancelledError):
            # İstemci bağlantıyı kesti — arka plan görevi çalışmaya devam eder
            pass

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{chat_id}/compact")
async def manual_compact(
    chat_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Manuel özetleme: en yeni birkaç mesaj hariç geçmişi sürekli özete katar."""
    result = await db.execute(
        select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id)
    )
    c = result.scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")

    msgs_result = await db.execute(
        select(Message).where(Message.chat_id == chat_id).order_by(Message.id)
    )
    # Imleç aktif yol uzerindeki indekstir (mesaj gonderme akisi ile ayni uzay)
    all_messages = _active_path(list(msgs_result.scalars().all()))
    _summary, _sc = _valid_cursor(c, len(all_messages))

    chat_dict = {
        "id": c.id, "model": c.model or config.MODEL_NAME,
        "summary": _summary, "summarized_count": _sc,
        "messages": [{"role": m.role, "content": m.content, "tokens": m.tokens}
                     for m in all_messages],
    }

    async with queue.slot():
        try:
            res = await chat.summarize_overflow(chat_dict, force=True)
        except chat.OllamaError as e:
            raise HTTPException(status_code=502, detail=str(e))

    if res is None:
        return {"compacted": False, "summarized_count": c.summarized_count,
                "detail": "Özetlenecek mesaj yok"}

    summary, new_sc = res
    comp_res = await _apply_compaction_db(db, c, all_messages, summary, new_sc)
    await db.commit()
    return {"compacted": True, "summarized_count": comp_res["summarized_count"], "token_count": comp_res["token_count"]}


@router.post("/{chat_id}/truncate")
async def truncate_chat(
    chat_id: str,
    message_id: int = Body(..., embed=True),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Verilen mesaji ve sonrasini aktif yol uzerinde siler (mesaj duzenle -> yeniden uret).
    Alt dallar ve gizli dugumler de temizlenir; token_count kalan aktif yoldan hesaplanir."""
    result = await db.execute(select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id))
    c = result.scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")
    msgs = list((await db.execute(
        select(Message).where(Message.chat_id == chat_id).order_by(Message.id)
    )).scalars().all())
    path = _active_path(msgs)
    idx = next((i for i, m in enumerate(path) if m.id == message_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="Mesaj bulunamadı")
    # Ozetlenmis onekten bir mesaj duzenleniyorsa ozet artik gecersiz
    if idx < (c.summarized_count or 0):
        _reset_summary(c)

    ch = _children_map(msgs)
    to_delete_ids: set[int] = set()
    stack = [m.id for m in path[idx:]]
    while stack:
        mid = stack.pop()
        if mid in to_delete_ids:
            continue
        to_delete_ids.add(mid)
        for child in ch.get(mid, []):
            stack.append(child.id)

    if to_delete_ids:
        await db.execute(delete(Message).where(Message.id.in_(to_delete_ids)))

    remaining_path = path[:idx]
    c.token_count = sum(
        m.tokens or 0 for m in remaining_path if not getattr(m, "hidden", False)
    )
    c.updated_at = _now()
    await db.commit()
    return {"deleted": len(to_delete_ids)}


@router.post("/{chat_id}/select-branch")
async def select_branch(
    chat_id: str,
    message_id: int = Body(..., embed=True),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Bir mesaji kardesleri arasinda AKTIF dal yapar (dallanma navigasyonu)."""
    result = await db.execute(select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id))
    c = result.scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")
    m = (await db.execute(
        select(Message).where(Message.id == message_id, Message.chat_id == chat_id)
    )).scalar_one_or_none()
    if not m:
        raise HTTPException(status_code=404, detail="Mesaj bulunamadı")
    _cond = (Message.parent_id.is_(None) if m.parent_id is None else Message.parent_id == m.parent_id)
    await db.execute(update(Message).where(Message.chat_id == chat_id, _cond).values(active=False))
    m.active = True
    # Dal ozetlenmis onegin icinde degistiyse ozet yeni yolla ortusmez
    if c.summarized_count:
        await db.flush()
        _all = list((await db.execute(
            select(Message).where(Message.chat_id == chat_id).order_by(Message.id)
        )).scalars().all())
        _path_ids = [x.id for x in _active_path(_all)]
        if m.id in _path_ids and _path_ids.index(m.id) < c.summarized_count:
            _reset_summary(c)
    await db.commit()
    return {"ok": True}


@router.post("/{chat_id}/messages/{message_id}/bookmark")
async def bookmark_message(
    chat_id: str,
    message_id: int,
    body: Optional[BookmarkIn] = Body(default=None),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    c_ok = (await db.execute(
        select(Chat.id).where(Chat.id == chat_id, Chat.user_id == user.id)
    )).scalar_one_or_none()
    if not c_ok:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")
    m = (await db.execute(
        select(Message).where(Message.id == message_id, Message.chat_id == chat_id)
    )).scalar_one_or_none()
    if not m:
        raise HTTPException(status_code=404, detail="Mesaj bulunamadı")
    if body is not None and body.bookmarked is not None:
        m.bookmarked = body.bookmarked
    else:
        m.bookmarked = not bool(m.bookmarked)
    await db.commit()
    return {"id": m.id, "bookmarked": bool(m.bookmarked)}


@router.post("/{chat_id}/fork")
async def fork_chat(
    chat_id: str,
    body: ForkIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Aktif yoldaki belirli bir mesaja kadar olan geçmişi yeni bir sohbete çatallar."""
    c = (await db.execute(
        select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id)
    )).scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")

    count_result = await db.execute(
        select(func.count()).select_from(Chat).where(Chat.user_id == user.id)
    )
    if (count_result.scalar() or 0) >= config.MAX_CHATS_PER_USER:
        raise HTTPException(status_code=400, detail="Maksimum sohbet sayısına ulaşıldı")

    all_msgs = list((await db.execute(
        select(Message).where(Message.chat_id == chat_id).order_by(Message.id)
    )).scalars().all())
    path = _active_path(all_msgs)
    idx = next((i for i, m in enumerate(path) if m.id == body.message_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="Mesaj bulunamadı")

    slice_msgs = path[:idx + 1]
    keep_summary = bool(c.summary) and len(slice_msgs) >= (c.summarized_count or 0)
    new_chat = Chat(
        id=str(uuid.uuid4()),
        user_id=user.id,
        title=f"{(c.title or 'Yeni sohbet')[:110]} (Dal)",
        model=c.model,
        system_prompt=c.system_prompt,
        summary=c.summary if keep_summary else None,
        summarized_count=(c.summarized_count or 0) if keep_summary else 0,
        token_count=sum(m.tokens or 0 for m in slice_msgs if not getattr(m, "hidden", False)),
    )
    db.add(new_chat)
    await db.flush()

    prev_new_id: Optional[int] = None
    for m in slice_msgs:
        nm = Message(
            chat_id=new_chat.id,
            role=m.role,
            content=m.content,
            tokens=m.tokens,
            model=m.model,
            attachments_json=m.attachments_json,
            sources_json=m.sources_json,
            tool_calls_json=m.tool_calls_json,
            kind=m.kind,
            hidden=bool(getattr(m, "hidden", False)),
            thinking=m.thinking,
            bookmarked=bool(getattr(m, "bookmarked", False)),
            eval_ms=getattr(m, "eval_ms", None),
            parent_id=prev_new_id,
            active=True,
        )
        db.add(nm)
        await db.flush()
        prev_new_id = nm.id

    proj_links = list((await db.execute(
        select(ProjectChat.project_id).where(ProjectChat.chat_id == chat_id)
    )).scalars().all())
    for pid in proj_links:
        db.add(ProjectChat(project_id=pid, chat_id=new_chat.id))

    await db.commit()
    await db.refresh(new_chat)
    out = _chat_to_dict(new_chat)
    out["project_ids"] = proj_links
    return out


@router.post("/{chat_id}/regenerate")
async def regenerate(
    chat_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Son asistan yanıtını sil ve aynı geçmişle yeniden üret."""
    result = await db.execute(
        select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id)
    )
    c = result.scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")

    msgs_result = await db.execute(
        select(Message).where(Message.chat_id == chat_id).order_by(Message.id)
    )
    all_messages = list(msgs_result.scalars().all())
    if not all_messages:
        raise HTTPException(status_code=400, detail="Yeniden üretilecek mesaj yok")

    path = _active_path(all_messages)
    visible = [m for m in path if not getattr(m, "hidden", False)]
    if not visible:
        raise HTTPException(status_code=400, detail="Yeniden üretilecek mesaj yok")

    last_visible = visible[-1]
    if last_visible.role == "assistant":
        if len(visible) < 2 or visible[-2].role != "user":
            raise HTTPException(status_code=400, detail="Son mesaj kullanıcıya ait değil")
        last_user_msg = visible[-2]
    elif last_visible.role == "user":
        last_user_msg = last_visible
    else:
        raise HTTPException(status_code=400, detail="Son mesaj kullanıcıya ait değil")

    u_idx = path.index(last_user_msg)
    trailing = path[u_idx + 1:]
    if trailing:
        trailing_ids = [m.id for m in trailing]
        await db.execute(delete(Message).where(Message.id.in_(trailing_ids)))
        path = path[:u_idx + 1]

    c.token_count = sum(
        m.tokens or 0 for m in path if not getattr(m, "hidden", False)
    )
    if trailing:
        await db.commit()

    _summary, _sc = _valid_cursor(c, len(path))
    rem_msgs = path[_sc:] if _sc > 0 else path
    gen_msgs = [
        {
            "role": m.role,
            "content": m.content,
            "tokens": m.tokens,
            "attachments": m.attachments(),
        }
        for m in rem_msgs
    ]
    proj_prompts: list[str] = []
    _p_rows = (await db.execute(
        select(Project.name, Project.system_prompt)
        .join(ProjectChat, ProjectChat.project_id == Project.id)
        .where(ProjectChat.chat_id == chat_id)
    )).all()
    for _pname, _psp in _p_rows:
        if _psp and _psp.strip():
            proj_prompts.append(f"[Proje: {_pname}]\n{_psp.strip()}")

    sys_parts = [
        p.strip()
        for p in (getattr(user, "persona", None), *proj_prompts, c.system_prompt)
        if p and p.strip()
    ]
    if sys_parts:
        gen_msgs = [
            {"role": "system", "content": "\n\n".join(sys_parts), "tokens": 0, "attachments": []}
        ] + gen_msgs

    chat_dict = {
        "id": c.id,
        "model": c.model or config.MODEL_NAME,
        "title": c.title,
        "token_count": c.token_count,
        "max_tokens": config.MAX_CHAT_TOKENS,
        "summary": _summary,
        "summarized_count": 0,
        "system_prompt": c.system_prompt or "",
        "persona": getattr(user, "persona", None) or "",
        "messages": gen_msgs,
    }

    # Model bazlı otomatik ayarlar (katalog: num_ctx/num_gpu)
    regen_options: dict = {}
    try:
        from ..services.model_tuner import model_overrides
        _mc_ctx, _mc_gpu = await model_overrides(db, c.model or config.MODEL_NAME)
        if _mc_ctx:
            regen_options["num_ctx"] = _mc_ctx
        if _mc_gpu:
            regen_options["num_gpu"] = _mc_gpu
    except Exception:
        pass

    async def event_stream():
        from ..services.background_task import cancellable_stream
        cancel_event = queue.register_cancel(chat_id)
        try:
            async with queue.slot():
                yield _sse({"type": "start"})
                # Ana makine kapaliysa (Wake-on-LAN): "uyandiriliyor" goster, uyandir
                from ..services import host_power
                _wake_evs: list[dict] = []

                async def _wake_emit(ev):
                    _wake_evs.append(ev)

                _wake = asyncio.ensure_future(host_power.wake_for_stream(
                    _wake_emit, c.model or config.MODEL_NAME))
                try:
                    while True:
                        done, _ = await asyncio.wait({_wake}, timeout=1.0)
                        while _wake_evs:
                            yield _sse(_wake_evs.pop(0))
                        if done:
                            break
                finally:
                    if not _wake.done():
                        _wake.cancel()
                try:
                    _wake.result()
                except host_power.HostAsleep as e:
                    yield _sse({"type": "error", "message": str(e)})
                    return
                done_event = None
                partial_text: list[str] = []
                partial_thinking: list[str] = []
                async for ev in cancellable_stream(
                        chat.stream_chat(chat_dict, gen_options=regen_options or None),
                        cancel_event):
                    if ev is None:
                        # Durduruldu — kismi cikti varsa normal yanit gibi kaydet
                        _pt = "".join(partial_text).strip()
                        if _pt:
                            done_event = {"type": "done", "content": _pt,
                                          "thinking": "".join(partial_thinking),
                                          "completion_tokens": _estimate_tokens(_pt)}
                        break
                    if ev["type"] == "delta":
                        partial_text.append(ev["text"])
                        yield _sse(ev)
                    elif ev["type"] == "thinking_delta":
                        partial_thinking.append(ev["text"])
                        yield _sse(ev)
                    elif ev["type"] in ("status", "tool"):
                        yield _sse(ev)
                    elif ev["type"] == "done":
                        done_event = ev
                if done_event:
                    ai_content = done_event["content"]
                    ai_tokens = done_event.get("completion_tokens", _estimate_tokens(ai_content))
                    async with database.async_session_maker() as db_stream:
                        c_fresh = await db_stream.get(Chat, chat_id)
                        db_stream.add(Message(
                            chat_id=chat_id,
                            role="assistant",
                            content=ai_content,
                            tokens=ai_tokens,
                            model=(c_fresh.model if c_fresh else c.model) or config.MODEL_NAME,
                            thinking=(done_event.get("thinking") or None),
                            eval_ms=done_event.get("eval_ms"),
                            parent_id=last_user_msg.id,
                            active=True,
                        ))
                        await db_stream.flush()
                        _rq2 = await db_stream.execute(
                            select(Message).where(Message.chat_id == chat_id).order_by(Message.id)
                        )
                        _ap2 = _active_path(list(_rq2.scalars().all()))
                        new_tokens = sum(
                            m.tokens or 0 for m in _ap2 if not getattr(m, "hidden", False)
                        )
                        if c_fresh:
                            c_fresh.token_count = new_tokens
                            c_fresh.updated_at = _now()
                        await db_stream.commit()
                        c.token_count = new_tokens
                yield _sse({"type": "done", "token_count": c.token_count,
                            "max_tokens": config.MAX_CHAT_TOKENS, "title": c.title})
        except chat.OllamaError as e:
            yield _sse({"type": "error", "message": str(e)})
        except asyncio.CancelledError:
            raise
        except Exception:
            yield _sse({"type": "error", "message": "Sunucu hatası"})
        finally:
            queue.clear_cancel(chat_id, cancel_event)

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/{chat_id}/stop")
async def stop_generation(
    chat_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Aktif uretimi GERCEKTEN durdurur.

    Iptal isareti konur; arka plan gorevi Ollama akisini kapatir (GPU'daki uretim
    durur), o ana kadar akan kismi cikti normal yanit gibi DB'ye kaydedilir ve
    kuyruk yuvasi birakilir — varsa siradaki istek hemen baslar.
    """
    result = await db.execute(
        select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")
    stopped = queue.request_cancel(chat_id)
    return {"stopped": stopped}


# ── Dosya yukleme ─────────────────────────────────────────────────────────────

@router.post("/{chat_id}/upload")
@limiter.limit("20/minute")
async def upload_file(
    chat_id: str,
    request: Request,
    file: UploadFile = File(...),
    direct_vision: bool = False,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    result = await db.execute(
        select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı")

    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Boş dosya")
    if len(raw) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Dosya {config.MAX_UPLOAD_MB}MB sınırını aşıyor")

    from ..safety.permissions import can_generate as _can_gen_img
    _can_edit = bool(config.IMAGE_GEN_ENABLED and _can_gen_img(user))

    async def event_stream():
        import asyncio
        q = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def progress_cb(stage, msg, current=0, total=0):
            asyncio.run_coroutine_threadsafe(
                q.put({"type": "progress", "stage": stage, "message": msg, "current": current, "total": total}),
                loop
            )

        yield _sse({"type": "progress", "stage": "start", "message": "İşlem başlatılıyor..."})

        # Vision modeli doğrudan görsel alıyorsa (direct_vision) Mistral/Tepegöz için
        # daha yüksek çözünürlük + daha çok görsel.
        _vmax_edge = config.VISION_MAX_EDGE if direct_vision else None
        _vmax_imgs = config.VISION_MAX_IMAGES if direct_vision else None
        task = asyncio.create_task(
            asyncio.to_thread(
                files.process_upload, user.username, chat_id, file.filename or "dosya", raw, progress_cb,
                max_edge=_vmax_edge, max_images=_vmax_imgs,
            )
        )

        while not task.done():
            try:
                ev = await asyncio.wait_for(q.get(), timeout=0.1)
                yield _sse(ev)
            except asyncio.TimeoutError:
                continue

        try:
            res = task.result()
        except Exception:
            yield _sse({"type": "error", "message": "Dosya işlenemedi"})
            return

        text_content = res["text"]
        image_paths = res["image_paths"]
        # Tek fotoğraf yüklemesi: orijinal dosya, sohbet ajanının edit_image /
        # generate_video araçları için kaynak olarak saklanır (model görsel
        # yetenekli olmasa da "bunu düzenle" çalışsın).
        edit_source_path = res["stored_path"] if (res.get("is_image") and _can_edit) else None
        # Seçili model görsel yetenekli değilse görseller saklanmaz (başka bir
        # modelle betimleme YOK); kullanıcıya "görsel desteği yok" bildirilir.
        if direct_vision:
            image_paths_to_store = image_paths
            images_ignored = 0
        else:
            image_paths_to_store = []
            images_ignored = len(image_paths)
            if not text_content.strip() and images_ignored and not edit_source_path:
                yield _sse({"type": "error", "message": "Seçili modelin görsel desteği yok"})
                return

        try:
            pending_files.set(user.username, chat_id, {
                "name": res["name"], "text": text_content,
                "num_images": res["num_images"] if direct_vision else 0,
                "image_paths": image_paths_to_store,
                "edit_source_path": edit_source_path,
            })
        except Exception:
            pass

        yield _sse({
            "type": "done",
            "result": {
                "name": res["name"],
                "num_images": res["num_images"],
                "images_ignored": images_ignored,
                "text_chars": len(text_content),
                "truncated": res["truncated"],
                "has_text": bool(text_content.strip()),
                "edit_source": bool(edit_source_path),
            }
        })

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.delete("/{chat_id}/upload")
async def clear_upload(
    chat_id: str,
    user: User = Depends(current_user),
):
    try:
        pending_files.clear(user.username, chat_id)
    except Exception:
        pass
    return {"cleared": True}
