"""Tests for personal-use upgrades: prompts, project workspaces, bookmarks, forking, search, translate tones, and export."""
from __future__ import annotations

import json
import httpx
import pytest
from sqlalchemy import select, text

from server import auth_v2, database
from server.auth_v2 import current_user
from server.database import Chat, Message, Project, User
from server.main import app
from server.routers import translate as tr


async def _make_user(username: str, persona: str | None = None) -> User:
    async with database.async_session_maker() as s:
        u = User(
            username=username,
            pass_hash=auth_v2.hash_password("StrongPass123!"),
            role="user",
            persona=persona,
        )
        s.add(u)
        await s.commit()
        await s.refresh(u)
        return u


@pytest.fixture
def client_as():
    def _as(user: User):
        app.dependency_overrides[current_user] = lambda: user
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    yield _as
    app.dependency_overrides.clear()


async def test_prompts_crud_shortcut_validation_and_isolation(client_as):
    u1 = await _make_user("prompt_u1")
    u2 = await _make_user("prompt_u2")

    async with client_as(u1) as c:
        # Invalid shortcut -> 422
        bad = await c.post("/api/v2/prompts", json={
            "title": "Bad",
            "content": "hello",
            "shortcut": "bad space!",
        })
        assert bad.status_code == 422

        # Create valid prompt with leading slash normalized
        r1 = await c.post("/api/v2/prompts", json={
            "title": "Mail Draft",
            "content": "Write email: {input}",
            "shortcut": "/mail",
            "category": "Writing",
            "pinned": True,
        })
        assert r1.status_code == 200
        p1 = r1.json()
        assert p1["shortcut"] == "mail"
        assert p1["pinned"] is True
        assert p1["use_count"] == 0

        # Duplicate shortcut (case-insensitive) -> 409
        dup = await c.post("/api/v2/prompts", json={
            "title": "Dup",
            "content": "x",
            "shortcut": "MAIL",
        })
        assert dup.status_code == 409

        # List prompts
        lst = await c.get("/api/v2/prompts")
        assert lst.status_code == 200
        assert len(lst.json()["prompts"]) == 1

        # Update prompt
        upd = await c.patch(f"/api/v2/prompts/{p1['id']}", json={"title": "Mail v2", "pinned": False})
        assert upd.status_code == 200
        assert upd.json()["title"] == "Mail v2"
        assert upd.json()["pinned"] is False

        # Increment use_count
        used = await c.post(f"/api/v2/prompts/{p1['id']}/use")
        assert used.status_code == 200
        assert used.json()["use_count"] == 1

    # Isolation: User B cannot read/modify/delete User A's prompt
    async with client_as(u2) as c2:
        assert (await c2.get("/api/v2/prompts")).json()["prompts"] == []
        assert (await c2.patch(f"/api/v2/prompts/{p1['id']}", json={"title": "hack"})).status_code == 404
        assert (await c2.delete(f"/api/v2/prompts/{p1['id']}")).status_code == 404
        assert (await c2.post(f"/api/v2/prompts/{p1['id']}/use")).status_code == 404

    async with client_as(u1) as c:
        d = await c.delete(f"/api/v2/prompts/{p1['id']}")
        assert d.status_code == 200 and d.json() == {"deleted": True}


async def test_projects_workspace_instructions_and_chat_linking(client_as):
    u = await _make_user("proj_user")
    async with client_as(u) as c:
        pr = await c.post("/api/v2/projects", json={
            "name": "Backend Refactor",
            "description": "API cleanup",
            "system_prompt": "Always suggest typed Python.",
            "color": "#2d5f8b",
        })
        assert pr.status_code == 200
        proj = pr.json()
        assert proj["system_prompt"] == "Always suggest typed Python."
        assert proj["color"] == "#2d5f8b"

        # Create chat inside project + one standalone chat
        c1 = await c.post("/api/v2/chats", json={"title": "In Project", "project_id": proj["id"]})
        c2 = await c.post("/api/v2/chats", json={"title": "Outside"})
        assert c1.status_code == 200 and c2.status_code == 200
        assert c1.json()["project_ids"] == [proj["id"]]

        # GET /projects/{id}/chats
        pc = await c.get(f"/api/v2/projects/{proj['id']}/chats")
        assert pc.status_code == 200
        assert [x["id"] for x in pc.json()] == [c1.json()["id"]]

        # GET /chats?project_id=...
        filtered = await c.get("/api/v2/chats", params={"project_id": proj["id"]})
        assert filtered.status_code == 200
        assert [x["id"] for x in filtered.json()["chats"]] == [c1.json()["id"]]

        # GET /chats includes project_ids
        all_chats = await c.get("/api/v2/chats")
        by_id = {x["id"]: x for x in all_chats.json()["chats"]}
        assert by_id[c1.json()["id"]]["project_ids"] == [proj["id"]]
        assert by_id[c2.json()["id"]]["project_ids"] == []

        # GET /chats/{id} includes projects metadata
        detail = await c.get(f"/api/v2/chats/{c1.json()['id']}")
        assert detail.status_code == 200
        assert detail.json()["projects"][0]["name"] == "Backend Refactor"
        assert detail.json()["projects"][0]["system_prompt"] == "Always suggest typed Python."


async def test_message_bookmarks_and_isolation(client_as):
    u1 = await _make_user("bm_u1")
    u2 = await _make_user("bm_u2")

    async with database.async_session_maker() as s:
        chat = Chat(id="bm-chat-1", user_id=u1.id, title="Bookmark Chat")
        s.add(chat)
        await s.flush()
        m1 = Message(chat_id=chat.id, role="assistant", content="Important answer", tokens=10, active=True)
        s.add(m1)
        await s.commit()
        await s.refresh(m1)

    async with client_as(u1) as c1:
        # Toggle on
        r_on = await c1.post(f"/api/v2/chats/{chat.id}/messages/{m1.id}/bookmark")
        assert r_on.status_code == 200
        assert r_on.json() == {"id": m1.id, "bookmarked": True}

        # GET /api/v2/chats/bookmarks must resolve before /{chat_id}
        bms = await c1.get("/api/v2/chats/bookmarks")
        assert bms.status_code == 200
        items = bms.json()["bookmarks"]
        assert len(items) == 1
        assert items[0]["message_id"] == m1.id
        assert items[0]["chat_title"] == "Bookmark Chat"

    async with client_as(u2) as c2:
        assert (await c2.get("/api/v2/chats/bookmarks")).json()["bookmarks"] == []
        assert (await c2.post(f"/api/v2/chats/{chat.id}/messages/{m1.id}/bookmark")).status_code == 404


async def test_chat_fork_copies_active_path_up_to_target_message(client_as):
    u = await _make_user("fork_user")

    async with database.async_session_maker() as s:
        proj = Project(id="fork-proj", user_id=u.id, name="Fork Proj")
        s.add(proj)
        chat = Chat(id="fork-chat", user_id=u.id, title="Original Chat", model="qwen3", system_prompt="Be concise")
        s.add(chat)
        await s.flush()
        from server.database import ProjectChat
        s.add(ProjectChat(project_id=proj.id, chat_id=chat.id))

        m1 = Message(chat_id=chat.id, role="user", content="Q1", tokens=5, parent_id=None, active=True)
        s.add(m1)
        await s.flush()
        m2_alt = Message(chat_id=chat.id, role="assistant", content="Alt A1", tokens=5, parent_id=m1.id, active=False)
        m2 = Message(chat_id=chat.id, role="assistant", content="A1", tokens=8, parent_id=m1.id, active=True, eval_ms=1200, bookmarked=True)
        s.add_all([m2_alt, m2])
        await s.flush()
        m3 = Message(chat_id=chat.id, role="user", content="Q2", tokens=6, parent_id=m2.id, active=True)
        s.add(m3)
        await s.flush()
        m4 = Message(chat_id=chat.id, role="assistant", content="A2", tokens=10, parent_id=m3.id, active=True)
        s.add(m4)
        await s.commit()

    async with client_as(u) as c:
        fr = await c.post(f"/api/v2/chats/{chat.id}/fork", json={"message_id": m2.id})
        assert fr.status_code == 200
        forked = fr.json()
        assert forked["title"].endswith("(Dal)")
        assert forked["project_ids"] == ["fork-proj"]

        detail = await c.get(f"/api/v2/chats/{forked['id']}")
        assert detail.status_code == 200
        msgs = detail.json()["messages"]
        assert [m["content"] for m in msgs] == ["Q1", "A1"]
        assert msgs[1]["eval_ms"] == 1200
        assert msgs[1]["bookmarked"] is True
        assert detail.json()["token_count"] == 13
        assert detail.json()["system_prompt"] == "Be concise"


async def test_search_chats_returns_message_id(client_as):
    u = await _make_user("search_user")
    async with database.async_session_maker() as s:
        await s.execute(text(
            "CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts "
            "USING fts5(content, content='messages', content_rowid='id', tokenize='unicode61')"
        ))
        c = Chat(id="search-chat", user_id=u.id, title="Searchable")
        s.add(c)
        await s.flush()
        m = Message(chat_id=c.id, role="assistant", content="Quantum entanglement explanation here", tokens=10, hidden=False)
        s.add(m)
        await s.flush()
        await s.execute(text("INSERT INTO messages_fts(rowid, content) VALUES (:id, :content)"), {"id": m.id, "content": m.content})
        await s.commit()

    async with client_as(u) as client:
        r = await client.get("/api/v2/chats/search", params={"q": "entanglement"})
        assert r.status_code == 200
        results = r.json()["results"]
        assert len(results) == 1
        assert results[0]["chat_id"] == "search-chat"
        assert results[0]["message_id"] == m.id


async def test_translate_tones_and_validation(client_as, monkeypatch):
    captured = {}

    async def fake_chunk(model, system, text, transport=None):
        captured["system"] = system
        return "Translated"

    async def fake_installed(transport=None):
        return ["translategemma:12b"]

    monkeypatch.setattr(tr, "_translate_chunk", fake_chunk)
    monkeypatch.setattr(tr, "_installed", fake_installed)

    assert tr.system_prompt("tr", "en") == tr.system_prompt("tr", "en", None)
    assert "formal" in tr.system_prompt("tr", "en", "formal").lower()

    u = await _make_user("tr_tone_u")
    async with client_as(u) as c:
        opts = await c.get("/api/v2/translate/options")
        assert opts.status_code == 200
        assert any(t["code"] == "formal" for t in opts.json()["tones"])

        bad = await c.post("/api/v2/translate", json={"text": "Selam", "target": "en", "tone": "pirate"})
        assert bad.status_code == 422

        ok = await c.post("/api/v2/translate", json={"text": "Selam", "source": "tr", "target": "en", "tone": "formal", "model": "m"})
        assert ok.status_code == 200
        assert "formal" in captured["system"].lower()


async def test_personal_data_export_excludes_secrets(client_as):
    u = await _make_user("export_user", persona="Speak concisely.")
    async with client_as(u) as c:
        p = (await c.post("/api/v2/projects", json={"name": "ExportProj", "color": "#b8562b"})).json()
        await c.post("/api/v2/prompts", json={"title": "MyPrompt", "content": "Hello", "shortcut": "hi"})
        ch = (await c.post("/api/v2/chats", json={"title": "ExportChat", "project_id": p["id"]})).json()

    async with database.async_session_maker() as s:
        m = Message(chat_id=ch["id"], role="user", content="Exported msg", tokens=4, bookmarked=True, active=True)
        s.add(m)
        await s.commit()

    async with client_as(u) as c:
        r = await c.get("/api/v2/auth/me/export")
        assert r.status_code == 200
        assert "attachment" in r.headers.get("content-disposition", "")
        data = r.json()
        assert data["profile"]["username"] == "export_user"
        assert data["profile"]["persona"] == "Speak concisely."
        assert "pass_hash" not in json.dumps(data)
        assert len(data["projects"]) == 1 and data["projects"][0]["name"] == "ExportProj"
        assert len(data["prompts"]) == 1 and data["prompts"][0]["shortcut"] == "hi"
        assert len(data["chats"]) == 1 and data["chats"][0]["messages"][0]["content"] == "Exported msg"
