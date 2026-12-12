"""Backend reliability and security hardening tests."""
from __future__ import annotations

import json
import httpx
import pytest
from sqlalchemy import select, text

from server import auth_v2, config, database, web_search
from server.database import ApiKey, Chat, GeneratedImage, Message, Session as DbSession, User
from server.main import app
from server.routers import ollama_openai, translate as tr
from server.routers.api_keys import _hash_key


async def _make_user(username: str, role: str = "user", password: str = "StrongPass123!",
                     gen: bool = False, persona: str | None = None) -> User:
    async with database.async_session_maker() as s:
        u = User(
            username=username,
            pass_hash=auth_v2.hash_password(password),
            role=role,
            can_generate_images=gen,
            persona=persona,
        )
        s.add(u)
        await s.commit()
        await s.refresh(u)
        return u


async def test_sqlite_pragma_foreign_keys_enabled():
    async with database.async_session_maker() as s:
        fk = (await s.execute(text("PRAGMA foreign_keys"))).scalar()
        jm = (await s.execute(text("PRAGMA journal_mode"))).scalar()
        bt = (await s.execute(text("PRAGMA busy_timeout"))).scalar()
    assert fk == 1
    assert str(jm).lower() in ("wal", "memory")
    assert bt == 15000


async def test_logout_without_or_with_expired_jwt_revokes_refresh_session():
    u = await _make_user("logout_user")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        login_res = await c.post("/api/v2/auth/login", json={
            "username": u.username,
            "password": "StrongPass123!",
        })
        assert login_res.status_code == 200
        refresh_cookie = login_res.cookies.get(auth_v2.REFRESH_COOKIE)
        assert refresh_cookie

        # Call logout with expired/invalid bearer JWT, only refresh cookie present
        logout_res = await c.post(
            "/api/v2/auth/logout",
            headers={"Authorization": "Bearer invalid.expired.jwt"},
            cookies={auth_v2.REFRESH_COOKIE: refresh_cookie},
        )
        assert logout_res.status_code == 200
        assert logout_res.json() == {"logged_out": True}

    async with database.async_session_maker() as s:
        sess = (await s.execute(
            select(DbSession).where(DbSession.refresh_hash == auth_v2._hash_token(refresh_cookie))
        )).scalar_one()
        assert sess.revoked is True


async def test_admin_create_user_and_non_admin_forbidden():
    admin = await _make_user("boss_admin", role="admin")
    regular = await _make_user("plain_user", role="user")

    try:
        app.dependency_overrides[auth_v2.current_user] = lambda: regular
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            r_forb = await c.post("/api/v2/admin/users", json={
                "username": "newguy",
                "password": "Password123!",
            })
        assert r_forb.status_code == 403

        app.dependency_overrides[auth_v2.current_user] = lambda: admin
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            r_ok = await c.post("/api/v2/admin/users", json={
                "username": "newguy",
                "password": "Password123!",
                "role": "user",
                "can_generate_images": True,
            })
            assert r_ok.status_code == 200
            body = r_ok.json()
            assert body["username"] == "newguy"
            assert body["role"] == "user"
            assert body["can_generate_images"] is True

            r_dup = await c.post("/api/v2/admin/users", json={
                "username": "newguy",
                "password": "Password123!",
            })
            assert r_dup.status_code == 409
    finally:
        app.dependency_overrides.clear()


async def test_openai_proxy_rejects_images_file_scoped_api_key(monkeypatch):
    u = await _make_user("scoped_user")
    raw_key = "loc_test_images_only_key_123456"
    async with database.async_session_maker() as s:
        s.add(ApiKey(user_id=u.id, name="img", key_hash=_hash_key(raw_key), scopes="images:file"))
        await s.commit()

    monkeypatch.setattr(ollama_openai, "_load_connections", lambda: [
        {"id": "yerel", "name": "Yerel", "is_local": True, "enabled": True, "api_key": None,
         "base_url": "http://127.0.0.1:11434"}
    ])

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post(
            "/api/v2/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {raw_key}"},
            json={"model": "qwen3:8b", "messages": [{"role": "user", "content": "hi"}]},
        )
    assert r.status_code == 403


async def test_chats_regenerate_with_hidden_message_and_preserves_parent_id(monkeypatch):
    u = await _make_user("regen_user", persona="Speak concisely.")
    async with database.async_session_maker() as s:
        c = Chat(id="chat-regen-1", user_id=u.id, title="Test", model="qwen3:8b",
                 system_prompt="Be helpful.")
        s.add(c)
        await s.flush()

        m_user = Message(chat_id=c.id, role="user", content="What is 2+2?", tokens=4,
                         parent_id=None, active=True)
        s.add(m_user)
        await s.flush()

        m_hidden = Message(chat_id=c.id, role="system", content="[Araç web sonucu]\n4",
                           tokens=50, hidden=True, kind="web_context",
                           parent_id=m_user.id, active=True)
        s.add(m_hidden)
        await s.flush()

        m_asst = Message(chat_id=c.id, role="assistant", content="Old answer", tokens=10,
                         parent_id=m_hidden.id, active=True)
        s.add(m_asst)
        c.token_count = 14
        await s.commit()
        user_msg_id = m_user.id
        hidden_id = m_hidden.id
        old_asst_id = m_asst.id

    captured_chat = {}

    async def fake_stream_chat(chat_dict, gen_options=None):
        captured_chat.update(chat_dict)
        yield {"type": "delta", "text": "4"}
        yield {"type": "done", "content": "4", "thinking": "", "completion_tokens": 2}

    monkeypatch.setattr("server.chat.stream_chat", fake_stream_chat)
    app.dependency_overrides[auth_v2.current_user] = lambda: u
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            r = await c.post("/api/v2/chats/chat-regen-1/regenerate")
            assert r.status_code == 200
            assert "data:" in r.text
    finally:
        app.dependency_overrides.clear()

    # Check system prompt & persona were included
    assert captured_chat["persona"] == "Speak concisely."
    assert captured_chat["system_prompt"] == "Be helpful."
    assert captured_chat["messages"][0]["role"] == "system"
    assert "Speak concisely." in captured_chat["messages"][0]["content"]
    assert "Be helpful." in captured_chat["messages"][0]["content"]

    async with database.async_session_maker() as s:
        msgs = (await s.execute(
            select(Message).where(Message.chat_id == "chat-regen-1").order_by(Message.id)
        )).scalars().all()
        assert len(msgs) == 2
        assert [m.role for m in msgs] == ["user", "assistant"]
        assert all(not m.hidden for m in msgs)
        assert msgs[0].id == user_msg_id
        assert msgs[1].content == "4"
        assert msgs[1].kind is None
        assert msgs[1].parent_id == user_msg_id
        assert msgs[1].active is True

        chat_row = await s.get(Chat, "chat-regen-1")
        assert chat_row.token_count == 6  # 4 (user) + 2 (new assistant)


async def test_translate_multichunk_preserves_paragraph_spacing(monkeypatch):
    u = await _make_user("tr_para_user")
    monkeypatch.setattr(tr, "CHUNK_CHARS", 50)

    def _split_small(text, limit=50):
        return tr.split_chunks(text, limit=50)

    # Split at 50 chars via monkeypatch on split_chunks default or direct function
    orig_split = tr.split_chunks
    monkeypatch.setattr(tr, "split_chunks", lambda text, limit=50: orig_split(text, limit=50))

    async def fake_chunk(model, system, text, transport=None):
        return f"[{text.strip()}]"

    monkeypatch.setattr(tr, "_translate_chunk", fake_chunk)
    app.dependency_overrides[auth_v2.current_user] = lambda: u
    try:
        src_text = ("Birinci paragraf metni burada yer aliyor.\n\n"
                    "Ikinci paragraf metni de burada yer aliyor.")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            r = await c.post("/api/v2/translate", json={
                "text": src_text,
                "source": "tr",
                "target": "en",
                "model": "m:1",
            })
        assert r.status_code == 200
        assert "\n\n" in r.json()["translation"]
        assert r.json()["translation"] == (
            "[Birinci paragraf metni burada yer aliyor.]\n\n"
            "[Ikinci paragraf metni de burada yer aliyor.]"
        )
    finally:
        app.dependency_overrides.clear()


async def test_web_search_ssrf_guard_blocks_loopback_and_metadata():
    assert await web_search._is_safe_public_url("http://127.0.0.1/admin") is False
    assert await web_search._is_safe_public_url("http://169.254.169.254/latest/meta-data/") is False
    assert await web_search._is_safe_public_url("http://localhost:8000/") is False
    assert await web_search._is_safe_public_url("http://10.0.0.1/") is False

    called = False

    async def fake_handler(request: httpx.Request):
        nonlocal called
        called = True
        return httpx.Response(200, text="secret")

    items = [
        {"title": "Local", "url": "http://127.0.0.1/secret", "body": ""},
        {"title": "Meta", "url": "http://169.254.169.254/latest/meta-data/", "body": ""},
    ]
    res = await web_search.fetch_pages(items, k=2, per_timeout=1.0)
    assert called is False
    assert all("content" not in it for it in res)


async def test_images_jobs_lists_only_active_for_current_user():
    u1 = await _make_user("img_u1", gen=True)
    u2 = await _make_user("img_u2", gen=True)
    async with database.async_session_maker() as s:
        s.add_all([
            GeneratedImage(id="j_queued".ljust(32, "0"), user_id=u1.id, user_prompt="cat", status="queued"),
            GeneratedImage(id="j_running".ljust(32, "0"), user_id=u1.id, user_prompt="wolf", status="running"),
            GeneratedImage(id="j_error".ljust(32, "0"), user_id=u1.id, user_prompt="dog", status="error", error="boom"),
            GeneratedImage(id="j_done".ljust(32, "0"), user_id=u1.id, user_prompt="bird", status="done"),
            GeneratedImage(id="j_other".ljust(32, "0"), user_id=u2.id, user_prompt="fish", status="running"),
        ])
        await s.commit()

    app.dependency_overrides[auth_v2.current_user] = lambda: u1
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            r = await c.get("/api/v2/images/jobs")
        assert r.status_code == 200
        jobs = r.json()["jobs"]
        statuses = {j["id"]: j["status"] for j in jobs}
        assert "j_queued".ljust(32, "0") in statuses
        assert "j_running".ljust(32, "0") in statuses
        assert "j_error".ljust(32, "0") not in statuses
        assert "j_done".ljust(32, "0") not in statuses
        assert "j_other".ljust(32, "0") not in statuses
    finally:
        app.dependency_overrides.clear()
