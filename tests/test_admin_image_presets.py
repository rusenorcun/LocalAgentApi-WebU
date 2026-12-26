import httpx
import pytest
from sqlalchemy import select

from server import database
from server.auth_v2 import current_user
from server.database import AuditLog, User
from server.main import app


async def make_user(name, role="user", **kw):
    async with database.async_session_maker() as s:
        u = User(username=name, pass_hash="x", role=role, **kw)
        s.add(u)
        await s.commit()
        return u


@pytest.fixture
def client_as():
    def _as(user):
        app.dependency_overrides[current_user] = lambda: user
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    yield _as
    app.dependency_overrides.clear()


async def _fresh(uid):
    async with database.async_session_maker() as s:
        return await s.get(User, uid)


async def test_patch_sets_list_and_users_endpoint_reports_effective(client_as):
    admin = await make_user("a1", role="admin")
    t = await make_user("t1", can_generate_images=True)
    async with client_as(admin) as c:
        r = await c.patch(f"/api/v2/admin/users/{t.id}/image-perms",
                          json={"allowed_image_presets": ["zimage", "qwen", "zimage"]})
        assert r.status_code == 200
        assert r.json()["allowed_image_presets"] == ["zimage", "qwen"]
        assert r.json()["effective_image_presets"] == ["zimage", "qwen"]
        users = (await c.get("/api/v2/admin/users")).json()["users"]
    row = next(u for u in users if u["id"] == t.id)
    assert row["allowed_image_presets"] == ["zimage", "qwen"]
    assert row["effective_image_presets"] == ["zimage", "qwen"]
    assert (await _fresh(t.id)).allowed_image_presets == "zimage,qwen"
    async with database.async_session_maker() as s:
        log = (await s.execute(select(AuditLog).where(AuditLog.action == "admin_set_image_presets"))).scalar_one()
    assert "t1" in log.detail and "varsayılan" in log.detail and "zimage,qwen" in log.detail


async def test_patch_null_resets_to_default_and_empty_list_means_none(client_as):
    admin = await make_user("a2", role="admin")
    t = await make_user("t2", allowed_image_presets="qwen")
    async with client_as(admin) as c:
        r = await c.patch(f"/api/v2/admin/users/{t.id}/image-perms", json={"allowed_image_presets": None})
        assert r.json()["allowed_image_presets"] is None
        assert r.json()["effective_image_presets"] == ["zimage", "qwen", "qwen21", "juggernaut", "ltx25"]
        r = await c.patch(f"/api/v2/admin/users/{t.id}/image-perms", json={"allowed_image_presets": []})
        assert r.json()["allowed_image_presets"] == [] and r.json()["effective_image_presets"] == []
    assert (await _fresh(t.id)).allowed_image_presets == ""


async def test_unknown_preset_is_422_and_changes_nothing(client_as):
    admin = await make_user("a3", role="admin")
    t = await make_user("t3", allowed_image_presets="zimage")
    async with client_as(admin) as c:
        r = await c.patch(f"/api/v2/admin/users/{t.id}/image-perms",
                          json={"can_generate_images": False, "allowed_image_presets": ["zimage", "dalle"]})
    assert r.status_code == 422
    fresh = await _fresh(t.id)
    assert fresh.allowed_image_presets == "zimage" and fresh.can_generate_images is True


async def test_flag_only_patch_does_not_touch_presets(client_as):
    admin = await make_user("a4", role="admin")
    t = await make_user("t4", allowed_image_presets="qwen")
    async with client_as(admin) as c:
        r = await c.patch(f"/api/v2/admin/users/{t.id}/image-perms", json={"can_generate_images": True})
    assert r.status_code == 200
    assert (await _fresh(t.id)).allowed_image_presets == "qwen"
    async with database.async_session_maker() as s:
        n = (await s.execute(select(AuditLog).where(AuditLog.action == "admin_set_image_presets"))).all()
    assert n == []


async def test_catalog_and_non_admin_forbidden(client_as):
    admin = await make_user("a5", role="admin")
    user = await make_user("u5")
    async with client_as(admin) as c:
        cat = (await c.get("/api/v2/admin/image-presets")).json()
    assert {x["key"] for x in cat} == {"zimage", "qwen", "qwen21", "juggernaut", "ltx25"}
    assert {x["key"] for x in cat if x["sensitive"]} == set()   # sansursuz modeller kaldirildi
    assert all(x["label"] for x in cat)
    async with client_as(user) as c:
        assert (await c.get("/api/v2/admin/image-presets")).status_code == 403
        assert (await c.patch(f"/api/v2/admin/users/{user.id}/image-perms",
                              json={"allowed_image_presets": ["qwen"]})).status_code == 403


async def test_video_preset_is_accepted_and_survives_round_trip(client_as):
    admin = await make_user("a6", role="admin")
    t = await make_user("t6", can_generate_images=True)
    async with client_as(admin) as c:
        for keys in (["zimage", "ltx25"], ["ltx25"]):
            r = await c.patch(f"/api/v2/admin/users/{t.id}/image-perms", json={"allowed_image_presets": keys})
            assert r.status_code == 200
            assert r.json()["allowed_image_presets"] == keys == r.json()["effective_image_presets"]
        users = (await c.get("/api/v2/admin/users")).json()["users"]
        row = next(u for u in users if u["id"] == t.id)
        assert row["allowed_image_presets"] == ["ltx25"] == row["effective_image_presets"]
        r = await c.patch(f"/api/v2/admin/users/{t.id}/image-perms", json={"allowed_image_presets": ["zimage"]})
        assert r.json()["effective_image_presets"] == ["zimage"]
    assert (await _fresh(t.id)).allowed_image_presets == "zimage"
