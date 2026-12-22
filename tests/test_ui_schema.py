"""Arayuzu besleyen tek kaynaklar: ayar semasi, ozellik listesi, uretim kipleri, model ozeti."""
import json
from types import SimpleNamespace

import httpx
import pytest

from server import config, database, settings
from server.auth_v2 import current_user, require_admin
from server.database import AuditLog, ModelCatalog, User
from server.main import app
from server.safety.permissions import features
from server.services import image_modes, model_overview


@pytest.fixture
def restore_settings():
    before = settings.current()
    yield
    for k, v in before.items():
        setattr(config, k, v)
    settings._FILE.unlink(missing_ok=True)


@pytest.fixture
async def admin():
    async with database.async_session_maker() as s:
        u = User(username="yonetici", pass_hash="x", role="admin")
        s.add(u)
        await s.commit()
    app.dependency_overrides[current_user] = lambda: u
    app.dependency_overrides[require_admin] = lambda: u
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c
    app.dependency_overrides.clear()


# ── Ayarlar ──

def test_every_setting_is_complete_and_unique():
    assert len(settings.BY_KEY) == len(settings.SETTINGS)
    for s in settings.SETTINGS:
        assert hasattr(config, s.key) and s.group in settings.GROUPS and s.label and s.desc
        assert isinstance(getattr(config, s.key), s.type), s.key
        if s.type is int:
            assert s.min is not None and s.max is not None, s.key


async def test_settings_api_returns_form_schema_and_applies(admin, restore_settings):
    groups = (await admin.get("/api/v2/admin/settings")).json()["groups"]
    assert [g["key"] for g in groups] == list(settings.GROUPS)
    items = {i["key"]: i for g in groups for i in g["items"]}
    assert set(items) == set(settings.BY_KEY)
    assert items["NUM_CTX"]["type"] == "int" and items["NUM_CTX"]["max"] == 131072

    r = (await admin.put("/api/v2/admin/settings", json={"changes": {
        "NUM_CTX": 10_000_000, "ALLOW_REGISTRATION": "false", "PROMPT_RAG": "  ", "JWT_SECRET": "x"}})).json()
    assert r["applied"] == {"NUM_CTX": 131072, "ALLOW_REGISTRATION": False,
                            "PROMPT_RAG": settings.DEFAULTS["PROMPT_RAG"]}
    items = {i["key"]: i for g in r["groups"] for i in g["items"]}
    assert items["NUM_CTX"]["value"] == config.NUM_CTX == 131072
    assert json.loads(settings._FILE.read_text("utf-8"))["NUM_CTX"] == 131072


def test_settings_init_ignores_broken_values(restore_settings):
    settings._FILE.write_text('{"NUM_CTX": "bozuk", "MAX_IMAGES_PER_FILE": 999, "YOK": 1}', "utf-8")
    before = config.NUM_CTX
    settings.init()
    assert config.NUM_CTX == before and config.MAX_IMAGES_PER_FILE == 50
    settings._FILE.write_text("[bozuk", "utf-8")
    settings.init()


# ── Ozellikler ──

def test_features_follow_role_and_server_switch(monkeypatch):
    adm = SimpleNamespace(role="admin", can_generate_images=False)
    usr = SimpleNamespace(role="user", can_generate_images=True)
    off = SimpleNamespace(role="user", can_generate_images=False)
    monkeypatch.setattr(config, "IMAGE_GEN_ENABLED", True)
    assert features(adm) == ["admin", "images", "nsfw"]
    assert features(usr) == ["images"] and features(off) == []
    monkeypatch.setattr(config, "IMAGE_GEN_ENABLED", False)
    assert features(adm) == ["admin", "nsfw"] and features(usr) == []


async def test_me_includes_features(admin):
    assert "admin" in (await admin.get("/api/v2/auth/me")).json()["features"]


# ── Uretim kipleri ──

@pytest.mark.parametrize("mode,kw,status", [
    ("generate", {}, None),
    ("generate", {"source_count": 2}, None),          # kaynaklar yok sayilir
    ("edit", {}, 422),
    ("edit", {"source_count": 3}, None),
    ("edit", {"source_count": 4}, 422),
    ("video", {"quality": "max"}, 422),
    ("video", {"source_count": 1}, None),
    ("video", {"source_count": 2}, 422),
])
def test_mode_rules(mode, kw, status):
    user = SimpleNamespace(role="admin")
    args = {"quality": "quality", "source_count": 0, **kw}
    if status is None:
        image_modes.check(image_modes.MODES[mode], user, **args)
    else:
        with pytest.raises(image_modes.ModeError) as e:
            image_modes.check(image_modes.MODES[mode], user, **args)
        assert e.value.status == status


# ── Model ozeti ──

def test_model_overview_has_one_row_per_model():
    rows = model_overview.merge(
        catalog=[{"id": 1, "ollama_name": "a", "display_name": "Zeki", "enabled": True, "is_default": False},
                 {"id": 2, "ollama_name": "strata/q", "display_name": "Hızlı", "enabled": True, "is_default": True},
                 {"id": 3, "ollama_name": "silinmis", "display_name": "Eski", "enabled": False, "is_default": False}],
        installed=[{"name": "a:latest", "size": 10}, {"name": "ozet", "size": 5}],
        running=[{"name": "a:latest", "size_vram": 7}],
        strata=[{"name": "strata/q", "title": "Q", "loaded": False}],
        helpers={"ozet", ""})
    assert [(r["ollama_name"], r["status"]) for r in rows] == [
        ("strata/q", "ready"), ("a", "loaded"), ("silinmis", "missing"), ("ozet", "ready")]
    assert rows[1]["size"] == 10 and rows[1]["size_vram"] == 7
    assert rows[0]["engine"] == "strata" and rows[0]["display_name"] == "Hızlı"
    assert rows[3]["helper"] is True and rows[3]["in_catalog"] is False


async def test_admin_models_endpoint(admin, monkeypatch):
    from server import chat

    async def tags():
        return [{"name": "kurulu", "size": 3}]

    async def ps():
        return []
    monkeypatch.setattr(chat, "list_models", tags)
    monkeypatch.setattr(chat, "running_models", ps)
    async with database.async_session_maker() as s:
        s.add(ModelCatalog(ollama_name="kurulu", name_i18n_json='{"tr": "Kurulu Model"}'))
        await s.commit()
    body = (await admin.get("/api/v2/models/admin")).json()
    row = next(m for m in body["models"] if m["ollama_name"] == "kurulu")
    assert body["ollama_online"] is True
    assert row["display_name"] == "Kurulu Model" and row["status"] == "ready" and row["in_catalog"] is True


# ── Etkinlik kaydı ──

async def test_audit_filters_by_partial_username_and_excluded_action(admin):
    async with database.async_session_maker() as s:
        s.add_all([
            AuditLog(username="ayse", action="login_ok"),
            AuditLog(username="ayse", action="token_refreshed"),
            AuditLog(username="can_1", action="login_ok"),
        ])
        await s.commit()

    async def rows(**params):
        r = await admin.get("/api/v2/admin/audit", params=params)
        return sorted((x["username"], x["action"]) for x in r.json()["logs"])

    assert await rows(username="ays", exclude="token_refreshed") == [("ayse", "login_ok")]
    assert await rows(action="token_refreshed") == [("ayse", "token_refreshed")]
    assert await rows(username="_") == [("can_1", "login_ok")]   # LIKE joker karakteri kacislanir
