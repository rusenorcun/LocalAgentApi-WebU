import io

import httpx
import pytest
from PIL import Image
from sqlalchemy import func, select

from server import config, database
from server.auth_v2 import current_user
from server.database import AuditLog, GeneratedImage, User
from server.main import app
from server.routers import images as images_router
from server.services import image_jobs, image_store


class OfflineComfy:
    async def health(self):
        return False


async def make_user(name, role="user", gen=False, nsfw=False, presets=None):
    async with database.async_session_maker() as s:
        u = User(username=name, pass_hash="x", role=role, can_generate_images=gen,
                 can_nsfw_images=nsfw, allowed_image_presets=presets)
        s.add(u)
        await s.commit()
        return u


@pytest.fixture
def client_as():
    def _as(user):
        app.dependency_overrides[current_user] = lambda: user
        app.dependency_overrides[images_router.get_comfy] = lambda: OfflineComfy()
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    yield _as
    app.dependency_overrides.clear()


async def test_user_without_flag_gets_403(client_as):
    u = await make_user("nogen")
    async with client_as(u) as c:
        assert (await c.get("/api/v2/images/presets")).status_code == 403
        assert (await c.post("/api/v2/images/jobs", json={"request": "x"})).status_code == 403


async def test_presets_offline(client_as):
    u = await make_user("gen", gen=True)
    async with client_as(u) as c:
        r = await c.get("/api/v2/images/presets")
    body = r.json()
    assert r.status_code == 200 and body["comfy_online"] is False and body["allow_nsfw"] is False
    assert {p["key"] for p in body["presets"]} == {"zimage", "qwen", "qwen21", "juggernaut"}
    assert all(p["available_qualities"] == [] for p in body["presets"])


async def test_create_job_passes_effective_nsfw(client_as, monkeypatch):
    seen = {}

    async def fake_enqueue(**kw):
        seen.update(kw)
        return "j1"

    monkeypatch.setattr(image_jobs, "enqueue", fake_enqueue)
    u = await make_user("gen2", gen=True, nsfw=True)   # eski bayrak etkisiz
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/jobs", json={
            "request": "kedi", "preset": "zimage", "quality": "max", "aspect": "3:4",
            "loras": [{"name": "a.safetensors", "strength": 0.7}]})
    assert r.json() == {"job_id": "j1"}
    assert seen["allow_nsfw"] is False and seen["user_id"] == u.id
    assert seen["preset"] == "zimage" and seen["loras"][0].name == "a.safetensors"


async def test_invalid_body_rejected(client_as):
    u = await make_user("gen3", gen=True)
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/jobs", json={"request": "x", "preset": "dalle"})
        assert r.status_code == 422
        r = await c.post("/api/v2/images/jobs", json={"request": "x", "loras": [{"name": "a"}] * 4})
        assert r.status_code == 422


async def test_job_of_other_user_is_404_but_admin_sees_it(client_as):
    owner = await make_user("owner", gen=True)
    other = await make_user("other", gen=True)
    admin = await make_user("boss", role="admin")
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(id="c" * 32, user_id=owner.id, user_prompt="x", status="done"))
        await s.commit()
    async with client_as(other) as c:
        assert (await c.get(f"/api/v2/images/jobs/{'c' * 32}")).status_code == 404
    async with client_as(admin) as c:
        r = await c.get(f"/api/v2/images/jobs/{'c' * 32}")
        assert r.status_code == 200 and r.json()["status"] == "done"


async def test_gallery_lists_only_own_done_images(client_as):
    u = await make_user("gal", gen=True)
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(id="d" * 32, user_id=u.id, user_prompt="a", status="done"))
        s.add(GeneratedImage(id="e" * 32, user_id=u.id, user_prompt="b", status="error"))
        await s.commit()
    async with client_as(u) as c:
        ids = [x["id"] for x in (await c.get("/api/v2/images")).json()["images"]]
    assert ids == ["d" * 32]


async def test_admin_sets_image_perms_and_me_reports(client_as):
    admin = await make_user("root", role="admin")
    target = await make_user("hedef")
    async with client_as(admin) as c:
        r = await c.patch(f"/api/v2/admin/users/{target.id}/image-perms",
                          json={"can_generate_images": True})
        assert r.status_code == 200
    # DB'den yeniden oku: yalniz istenen bayrak degismis olmali
    async with database.async_session_maker() as s:
        fresh = await s.get(User, target.id)
        assert fresh.can_generate_images is True and fresh.can_nsfw_images is False
    async with client_as(fresh) as c:
        me = (await c.get("/api/v2/auth/me")).json()
    assert me["can_generate_images"] is True and me["can_nsfw_images"] is False
    # Kisiye ozel yetiskin icerik izni kaldirildi: sessizce yutulmaz
    async with client_as(admin) as c:
        r = await c.patch(f"/api/v2/admin/users/{target.id}/image-perms",
                          json={"can_nsfw_images": True})
        assert r.status_code == 422
        me = (await c.get("/api/v2/auth/me")).json()
    assert me["can_generate_images"] is True and me["can_nsfw_images"] is True   # admin rolu
    async with database.async_session_maker() as s:
        n = (await s.execute(select(func.count()).select_from(AuditLog)
                             .where(AuditLog.action == "admin_set_image_perms"))).scalar()
    assert n == 1


async def test_image_perms_unknown_user_404_and_non_admin_403(client_as):
    admin = await make_user("root2", role="admin")
    plain = await make_user("plain", gen=True)
    target = await make_user("hedef2")
    async with client_as(admin) as c:
        r = await c.patch("/api/v2/admin/users/99999/image-perms", json={"can_generate_images": True})
        assert r.status_code == 404
    async with client_as(plain) as c:
        r = await c.patch(f"/api/v2/admin/users/{target.id}/image-perms",
                          json={"can_generate_images": True})
        assert r.status_code == 403
    async with database.async_session_maker() as s:
        assert (await s.get(User, target.id)).can_generate_images is False


# --- dosya / silme / iptal / yetki yuzeyleri ---------------------------------

def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 48), (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()


async def make_done_image(owner, image_id, status="done"):
    """Gercek PNG + webp'yi image_store.save ile yaz, DB satiri ekle."""
    png = _png_bytes()
    rel, trel, w, h = image_store.save(owner.id, image_id, png)
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(id=image_id, user_id=owner.id, user_prompt="x", status=status,
                             file_path=rel, thumb_path=trel, width=w, height=h))
        await s.commit()
    return png, rel, trel


async def test_file_access_owner_other_admin(client_as):
    owner = await make_user("fo", gen=True)
    other = await make_user("fother", gen=True)
    admin = await make_user("fadmin", role="admin")
    iid = "a1" * 16
    png, rel, trel = await make_done_image(owner, iid)
    async with client_as(owner) as c:
        r = await c.get(f"/api/v2/images/{iid}/file")
        assert r.status_code == 200 and r.content == png
        assert r.headers["content-type"] == "image/png"
        t = await c.get(f"/api/v2/images/{iid}/file?thumb=1")
        assert t.status_code == 200 and t.headers["content-type"] == "image/webp"
        assert t.content[:4] == b"RIFF"
    async with client_as(other) as c:
        assert (await c.get(f"/api/v2/images/{iid}/file")).status_code == 404
        assert (await c.get(f"/api/v2/images/{iid}/file?thumb=1")).status_code == 404
    async with client_as(admin) as c:
        r = await c.get(f"/api/v2/images/{iid}/file")
        assert r.status_code == 200 and r.content == png


@pytest.mark.parametrize("bad", ["secret.txt", "images/../secret.txt", "ABS"])
async def test_file_path_outside_images_dir_is_not_served(client_as, bad):
    owner = await make_user("trav", gen=True)
    secret = config.DATA_DIR / "secret.txt"
    secret.write_text("TOP-SECRET-CONTENT", encoding="utf-8")
    path = secret.as_posix() if bad == "ABS" else bad
    iid = "b2" * 16
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(id=iid, user_id=owner.id, user_prompt="x", status="done",
                             file_path=path, thumb_path=path))
        await s.commit()
    async with client_as(owner) as c:
        for url in (f"/api/v2/images/{iid}/file", f"/api/v2/images/{iid}/file?thumb=1"):
            r = await c.get(url)
            assert r.status_code == 404
            assert b"TOP-SECRET" not in r.content
    # silme yolu da dis dosyaya dokunmamali
    async with client_as(owner) as c:
        assert (await c.delete(f"/api/v2/images/{iid}")).status_code == 200
    assert secret.exists()


async def test_delete_owner_other_admin(client_as):
    owner = await make_user("do", gen=True)
    other = await make_user("dother", gen=True)
    admin = await make_user("dadmin", role="admin")
    iid = "c3" * 16
    _, rel, trel = await make_done_image(owner, iid)
    async with client_as(other) as c:
        assert (await c.delete(f"/api/v2/images/{iid}")).status_code == 404
    assert image_store.resolve(rel).exists() and image_store.resolve(trel).exists()
    async with database.async_session_maker() as s:
        assert await s.get(GeneratedImage, iid) is not None
    async with client_as(owner) as c:
        r = await c.delete(f"/api/v2/images/{iid}")
        assert r.status_code == 200 and r.json() == {"deleted": True}
    assert not image_store.resolve(rel).exists() and not image_store.resolve(trel).exists()
    async with database.async_session_maker() as s:
        assert await s.get(GeneratedImage, iid) is None
    # admin baskasinin gorselini silebilir
    iid2 = "c4" * 16
    _, rel2, trel2 = await make_done_image(owner, iid2)
    async with client_as(admin) as c:
        assert (await c.delete(f"/api/v2/images/{iid2}")).status_code == 200
    assert not image_store.resolve(rel2).exists()
    async with database.async_session_maker() as s:
        assert await s.get(GeneratedImage, iid2) is None


async def test_cancel_other_users_job_is_404(client_as):
    owner = await make_user("co", gen=True)
    other = await make_user("cother", gen=True)
    iid = "d4" * 16
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(id=iid, user_id=owner.id, user_prompt="x", status="queued"))
        await s.commit()
    async with client_as(other) as c:
        assert (await c.post(f"/api/v2/images/jobs/{iid}/cancel")).status_code == 404


async def test_feature_disabled_returns_503_even_for_admin(client_as, monkeypatch):
    monkeypatch.setattr(config, "IMAGE_GEN_ENABLED", False)
    admin = await make_user("boss2", role="admin")
    async with client_as(admin) as c:
        assert (await c.get("/api/v2/images/presets")).status_code == 503
        assert (await c.post("/api/v2/images/jobs", json={"request": "x"})).status_code == 503


async def test_revoked_flag_blocks_own_job_and_file(client_as):
    # Bayrak her uc noktayi kapatir: kendi mevcut isine bile erisim yok (belgelenmis davranis)
    u = await make_user("revoked", gen=False)
    iid = "e5" * 16
    await make_done_image(u, iid)
    async with client_as(u) as c:
        assert (await c.get(f"/api/v2/images/jobs/{iid}")).status_code == 403
        assert (await c.get(f"/api/v2/images/{iid}/file")).status_code == 403


class _BadInfo(dict):
    """Her node icin dict olmayan giris dondurur -> validate() AttributeError atar."""

    def get(self, key, default=None):
        return "bozuk"


class MalformedComfy:
    async def health(self):
        return True

    async def object_info(self):
        return _BadInfo(KSampler=None)

    async def list_models(self, kind):
        return []


async def test_presets_malformed_object_info_does_not_500(client_as):
    u = await make_user("gen4", gen=True)
    images_router._info_cache.update(at=0.0, data=None)
    async with client_as(u) as c:
        app.dependency_overrides[images_router.get_comfy] = lambda: MalformedComfy()
        r = await c.get("/api/v2/images/presets")
    images_router._info_cache.update(at=0.0, data=None)
    assert r.status_code == 200
    body = r.json()
    assert body["comfy_online"] is True
    assert all(p["available_qualities"] == [] for p in body["presets"])


async def test_presets_hide_unapproved_models_and_mark_sensitive(client_as, sensitive_qwen21):
    admin = await make_user("padm", role="admin")
    async with client_as(admin) as c:
        body = (await c.get("/api/v2/images/presets")).json()
    assert {p["key"] for p in body["presets"]} == {"zimage", "qwen", "qwen21", "juggernaut"}
    assert {p["key"] for p in body["presets"] if p["sensitive"]} == {"qwen21"}

    granted = await make_user("pgr", gen=True, presets="zimage,qwen21")
    async with client_as(granted) as c:
        keys = {p["key"] for p in (await c.get("/api/v2/images/presets")).json()["presets"]}
    assert keys == {"zimage", "qwen21"}


async def test_create_job_forbidden_for_unapproved_preset(client_as, monkeypatch, sensitive_qwen21):
    enq = []

    async def fake_enqueue(**kw):
        enq.append(kw)
        return "j1"

    monkeypatch.setattr(image_jobs, "enqueue", fake_enqueue)
    u = await make_user("pj1", gen=True)
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/jobs", json={"request": "x", "preset": "qwen21"})
        assert r.status_code == 403 and r.json()["detail"] == "Bu model için izniniz yok"
        assert enq == []
        assert (await c.post("/api/v2/images/jobs", json={"request": "x", "preset": "auto"})).status_code == 200
    u.allowed_image_presets = "qwen21"   # admin onayi
    async with client_as(u) as c:
        assert (await c.post("/api/v2/images/jobs", json={"request": "x", "preset": "qwen21"})).status_code == 200


async def test_create_job_with_no_models_is_forbidden_even_for_auto(client_as):
    u = await make_user("pj2", gen=True, presets="")
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/jobs", json={"request": "x", "preset": "auto"})
        assert r.status_code == 403
        assert (await c.get("/api/v2/images/presets")).json()["presets"] == []


async def test_blank_studio_request_is_rejected_and_request_is_stripped(client_as, monkeypatch):
    seen = {}

    async def fake_enqueue(**kw):
        seen.update(kw)
        return "j1"

    monkeypatch.setattr(image_jobs, "enqueue", fake_enqueue)
    u = await make_user("blank", gen=True)
    async with client_as(u) as c:
        for bad in ("", "   ", "\n\t"):
            assert (await c.post("/api/v2/images/jobs", json={"request": bad})).status_code == 422
        assert seen == {}
        assert (await c.post("/api/v2/images/jobs", json={"request": "  kedi  "})).status_code == 200
    assert seen["request"] == "kedi"


# ── Duzenleme: yukleme + edit isi ─────────────────────────────────────────────
from datetime import datetime as _dt, timedelta as _td, timezone as _tz  # noqa: E402

from server.database import ImageUpload  # noqa: E402


def _jpeg(size=(320, 240)):
    buf = io.BytesIO()
    Image.new("RGB", size, (10, 120, 200)).save(buf, "JPEG")
    return buf.getvalue()


async def _done_row(user, job_id):
    rel, thumb, w, h = image_store.save(user.id, job_id, _jpeg_png())
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(id=job_id, user_id=user.id, status="done", quality="fast",
                             user_prompt="k", file_path=rel, thumb_path=thumb, width=w, height=h))
        await s.commit()


def _jpeg_png():
    buf = io.BytesIO()
    Image.new("RGB", (64, 64)).save(buf, "PNG")
    return buf.getvalue()


async def test_upload_stores_png_and_serves_only_to_owner(client_as):
    u = await make_user("up1", gen=True)
    other = await make_user("up1b", gen=True)
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/uploads", files={"file": ("a.jpg", _jpeg(), "image/jpeg")})
        assert r.status_code == 200, r.text
        body = r.json()
        assert (body["width"], body["height"]) == (320, 240)
        f = await c.get(f"/api/v2/images/uploads/{body['upload_id']}/file")
        assert f.status_code == 200 and f.content[:4] == b"\x89PNG"
    async with client_as(other) as c:
        assert (await c.get(f"/api/v2/images/uploads/{body['upload_id']}/file")).status_code == 404


async def test_upload_rejects_non_image(client_as):
    u = await make_user("up2", gen=True)
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/uploads", files={"file": ("a.txt", b"hello", "text/plain")})
    assert r.status_code == 400


async def test_upload_prunes_expired_uploads(client_as):
    u = await make_user("up3", gen=True)
    rel, w, h = image_store.save_upload(u.id, "old1", _jpeg())
    async with database.async_session_maker() as s:
        s.add(ImageUpload(id="old1", user_id=u.id, file_path=rel, width=w, height=h,
                          created_at=_dt.now(_tz.utc) - _td(hours=config.IMAGE_UPLOAD_TTL_HOURS + 1)))
        await s.commit()
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/uploads", files={"file": ("a.jpg", _jpeg(), "image/jpeg")})
    new_id = r.json()["upload_id"]
    async with database.async_session_maker() as s:
        assert await s.get(ImageUpload, "old1") is None
        assert await s.get(ImageUpload, new_id) is not None
    assert not (config.DATA_DIR / rel).exists()


async def test_edit_job_requires_owned_sources(client_as, monkeypatch):
    seen = {}

    async def fake_enqueue(**kw):
        seen.update(kw)
        return "e1"

    monkeypatch.setattr(image_jobs, "enqueue", fake_enqueue)
    u = await make_user("ed1", role="admin")
    other = await make_user("ed1b", gen=True)
    await _done_row(u, "mine1")
    await _done_row(other, "theirs1")
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/jobs", json={"request": "kırmızı yap", "mode": "edit"})
        assert r.status_code == 422
        r = await c.post("/api/v2/images/jobs", json={
            "request": "x", "mode": "edit", "sources": [{"kind": "image", "id": "theirs1"}]})
        assert r.status_code == 404
        r = await c.post("/api/v2/images/jobs", json={
            "request": "kırmızı yap", "mode": "edit", "quality": "fast",
            "sources": [{"kind": "image", "id": "mine1"}]})
    assert r.json() == {"job_id": "e1"}
    assert seen["mode"] == "edit" and seen["sources"] == [{"kind": "image", "id": "mine1"}]
    assert seen["allow_nsfw"] is True and seen["quality"] == "fast"
    async with database.async_session_maker() as s:
        logs = (await s.execute(select(AuditLog).where(AuditLog.action == "image_edit"))).scalars().all()
    assert any("image:mine1" in (x.detail or "") for x in logs)


async def test_edit_job_needs_edit_preset_permission(client_as):
    u = await make_user("ed2", gen=True, presets="zimage")
    await _done_row(u, "mine2")
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/jobs", json={
            "request": "x", "mode": "edit", "sources": [{"kind": "image", "id": "mine2"}]})
    assert r.status_code == 403


async def test_edit_job_rejects_too_many_sources(client_as):
    u = await make_user("ed3", gen=True)
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/jobs", json={
            "request": "x", "mode": "edit", "sources": [{"kind": "image", "id": f"i{i}"} for i in range(4)]})
    assert r.status_code == 422


def _mode(body, key):
    return next((m for m in body["modes"] if m["key"] == key), None)


async def test_presets_offline_reports_edit_unavailable(client_as):
    u = await make_user("ed4", gen=True)
    async with client_as(u) as c:
        body = (await c.get("/api/v2/images/presets")).json()
    edit = _mode(body, "edit")
    assert edit["available"] is False and edit["qualities"] == [] and edit["missing"] == ["ComfyUI çevrimdışı"]
    assert all(p["supports_edit"] is False for p in body["presets"])


# ── Video ─────────────────────────────────────────────────────────────────────
MP4 = bytes(range(256)) * 8


async def _video_row(user, job_id):
    rel, thumb, w, h = image_store.save_video(user.id, job_id, MP4, _jpeg_png())
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(id=job_id, user_id=user.id, status="done", quality="fast", mode="video",
                             preset="ltx25", duration_s=5, user_prompt="k", file_path=rel,
                             thumb_path=thumb, width=w, height=h))
        await s.commit()


def _capture(monkeypatch):
    calls = []

    async def fake_enqueue(**kw):
        calls.append(kw)
        return "v1"

    monkeypatch.setattr(image_jobs, "enqueue", fake_enqueue)
    return calls


async def test_video_job_defaults_and_from_image(client_as, monkeypatch):
    calls = _capture(monkeypatch)
    u = await make_user("vj1", gen=True, presets="ltx25")   # yalniz video izni
    await _done_row(u, "vsrc")
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/jobs", json={"request": "kedi", "mode": "video", "aspect": "9:16"})
        assert r.json() == {"job_id": "v1"}
        r = await c.post("/api/v2/images/jobs", json={
            "request": "x", "mode": "video", "quality": "fast", "duration_s": 10,
            "sources": [{"kind": "image", "id": "vsrc"}]})
        assert r.status_code == 200
    a, b = calls
    assert (a["mode"], a["duration_s"], a["quality"], a["aspect"], a["sources"]) == ("video", 5, "quality", "9:16", [])
    assert (b["duration_s"], b["sources"]) == (10, [{"kind": "image", "id": "vsrc"}])
    async with database.async_session_maker() as s:
        logs = (await s.execute(select(AuditLog).where(AuditLog.action == "video_from_image"))).scalars().all()
    assert [x.detail for x in logs] == ["image:vsrc"]


async def test_video_job_validation_and_permission(client_as, monkeypatch):
    calls = _capture(monkeypatch)
    u = await make_user("vj2", gen=True)
    other = await make_user("vj2b", gen=True)
    denied = await make_user("vj2c", gen=True, presets="zimage")
    for i in ("vs1", "vs2"):
        await _done_row(u, i)
    await _done_row(other, "vtheirs")
    await _video_row(u, "vvid")

    async def post(c, **kw):
        return (await c.post("/api/v2/images/jobs", json={"request": "x", "mode": "video", **kw})).status_code

    def src(*ids):
        return [{"kind": "image", "id": i} for i in ids]

    async with client_as(u) as c:
        assert await post(c, quality="max") == 422
        assert await post(c, duration_s=4) == 422
        assert await post(c, sources=src("vs1", "vs2")) == 422
        for bad in ("vtheirs", "vvid", "yok"):
            assert await post(c, sources=src(bad)) == 404
        assert await post(c, mode="edit", sources=src("vvid")) == 404
    async with client_as(denied) as c:
        assert await post(c) == 403
    assert calls == []


async def test_video_file_range_thumb_job_dict_and_delete(client_as):
    u = await make_user("vf1", gen=True)
    await _video_row(u, "vfile")
    await _done_row(u, "vimg")
    async with client_as(u) as c:
        r = await c.get("/api/v2/images/vfile/file")
        assert r.status_code == 200 and r.headers["content-type"] == "video/mp4" and r.content == MP4
        assert r.headers["accept-ranges"] == "bytes"
        r = await c.get("/api/v2/images/vfile/file", headers={"Range": "bytes=100-199"})
        assert r.status_code == 206 and r.content == MP4[100:200]
        assert r.headers["content-range"] == f"bytes 100-199/{len(MP4)}"
        assert r.headers["content-type"] == "video/mp4"
        t = await c.get("/api/v2/images/vfile/file?thumb=1")
        assert t.headers["content-type"] == "image/webp" and t.content[:4] == b"RIFF"
        jobs = {x["id"]: x for x in (await c.get("/api/v2/images")).json()["images"]}
        assert (jobs["vfile"]["mode"], jobs["vfile"]["preset"], jobs["vfile"]["duration_s"]) == ("video", "ltx25", 5)
        assert jobs["vimg"]["duration_s"] is None
        assert (await c.delete("/api/v2/images/vfile")).status_code == 200
    assert not image_store.resolve(f"images/{u.id}/vfile.mp4").exists()
    assert not image_store.resolve(f"images/{u.id}/vfile.webp").exists()


def _info_for(*workflows):
    """Verilen graflardaki node'lari tanimlayan en kucuk object_info."""
    return {n["class_type"]: {"input": {"required": {}}} for wf in workflows for n in wf.values()}


class VideoComfy(MalformedComfy):
    def __init__(self, info):
        self.info = info

    async def object_info(self):
        return self.info


async def test_presets_video_fields(client_as):
    from server.services.video_presets import VIDEO_PRESETS
    from server.services.workflow_builder import build_video
    p = VIDEO_PRESETS["ltx25"]
    text = build_video(p, "x", "", 832, 448, 121, 0)
    image = build_video(p, "x", "", 832, 448, 121, 0, "x.png")
    u = await make_user("vp1", gen=True, presets="ltx25")
    denied = await make_user("vp2", gen=True, presets="zimage")

    async def get(user, comfy):
        images_router._info_cache.update(at=0.0, data=None)
        async with client_as(user) as c:
            app.dependency_overrides[images_router.get_comfy] = lambda: comfy
            body = (await c.get("/api/v2/images/presets")).json()
        images_router._info_cache.update(at=0.0, data=None)
        return body

    full = await get(u, VideoComfy(_info_for(image)))
    assert full["presets"] == []            # video preseti gorsel listesine karismaz
    assert [m["key"] for m in full["modes"]] == ["video"]   # izinsiz kip hic listelenmez
    video = _mode(full, "video")
    assert video["available"] is True and video["max_sources"] == 1 and video["missing"] == []
    assert video["qualities"] == ["fast", "quality"] and video["durations"] == [3, 5, 10]
    only_text = _mode(await get(u, VideoComfy(_info_for(text))), "video")
    assert only_text["available"] is True and only_text["max_sources"] == 0
    broken = _mode(await get(u, VideoComfy({"UNETLoader": {"input": {"required": {}}}})), "video")
    assert broken["available"] is False and "Eksik node: SaveVideo" in broken["missing"]
    off = _mode(await get(u, OfflineComfy()), "video")
    assert off["available"] is False and off["missing"] == ["ComfyUI çevrimdışı"]
    no = await get(denied, VideoComfy(_info_for(image)))
    assert [m["key"] for m in no["modes"]] == ["generate"]
