import asyncio
import base64
import io
import secrets

import httpx
import pytest
from PIL import Image
from sqlalchemy import select

from server import config, database
from server.database import ApiKey, AuditLog, GeneratedImage, User
from server.main import app
from server.routers import images as images_router
from server.routers import images_api
from server.routers.api_keys import _hash_key
from server.services import image_jobs, image_pipeline, image_store

GEN = "/api/v2/openai/v1/images/generations"


def big_png(w=2000, h=1000):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (10, 120, 200)).save(buf, "PNG")
    return buf.getvalue()


class Comfy:
    def __init__(self, healthy=True):
        self.healthy = healthy

    async def health(self):
        return self.healthy


def ok_pipeline(preset="zimage"):
    async def fake_run(spec, *, comfy, on_stage, should_free):
        return image_pipeline.JobResult(preset=preset, quality=spec.quality, title="Kedi",
                                        final_prompt="a cat", negative="", seed=7, width=2000,
                                        height=1000, workflow={}, png=big_png())
    return fake_run


async def slow_pipeline(spec, *, comfy, on_stage, should_free):
    await asyncio.sleep(30)


@pytest.fixture(autouse=True)
async def _env(monkeypatch):
    image_jobs._reset_for_tests()
    images_api._active.clear()
    monkeypatch.setattr(image_jobs, "comfy_factory", lambda: object())
    monkeypatch.setattr(images_api, "_POLL_S", 0.02)
    app.dependency_overrides[images_router.get_comfy] = lambda: Comfy()
    yield
    app.dependency_overrides.clear()
    # stop() yarim kalan _process gorevlerini beklemez: aktif isleri once iptal edip bitirelim ki son DB
    # yazimlari dongu kapanmadan tamamlansin (aksi halde aiosqlite is parcacigi "Event loop is closed" uyarir).
    async with database.async_session_maker() as s:
        active = (await s.execute(select(GeneratedImage.id).where(
            GeneratedImage.status.in_(("queued", "running"))))).scalars().all()
    for jid in active:
        await _cancel_and_settle(jid)
    await image_jobs.stop()
    pending = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    if pending:
        await asyncio.wait(pending, timeout=3)
    image_jobs._reset_for_tests()


async def _cancel_and_settle(job_id, timeout=5.0):
    """Calisan isi iptal edip DB'de terminal duruma gelmesini bekler (teardown'da yarim is kalmasin)."""
    await image_jobs.cancel(job_id)
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        async with database.async_session_maker() as s:
            if (await s.get(GeneratedImage, job_id)).status in ("done", "error", "cancelled"):
                return
        await asyncio.sleep(0.02)
    raise AssertionError("is iptal edilemedi")


async def make_key(*, scopes="", gen=True, role="user", presets=None, revoked=False):
    raw = "loc_" + secrets.token_urlsafe(24)
    async with database.async_session_maker() as s:
        u = User(username="u" + secrets.token_hex(4), pass_hash="x", role=role,
                 can_generate_images=gen, allowed_image_presets=presets)
        s.add(u)
        await s.flush()
        k = ApiKey(user_id=u.id, name="ci-key", key_hash=_hash_key(raw), scopes=scopes, revoked=revoked)
        s.add(k)
        await s.commit()
        return raw, u, k


def client(raw=None):
    headers = {"Authorization": f"Bearer {raw}"} if raw else {}
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", headers=headers)


# --- kimlik / scope / izin ----------------------------------------------------

async def test_missing_invalid_and_revoked_key_are_401():
    raw_revoked, *_ = await make_key(revoked=True)
    async with client() as c:
        assert (await c.post(GEN, json={"prompt": "x"})).status_code == 401
    async with client("loc_yok") as c:
        assert (await c.post(GEN, json={"prompt": "x"})).status_code == 401
    async with client(raw_revoked) as c:
        assert (await c.post(GEN, json={"prompt": "x"})).status_code == 401


@pytest.mark.parametrize("scopes,status", [("", 200), ("images", 200), ("images:file", 200),
                                           ("images:inline", 200), ("chat", 403), ("read,write", 403)])
async def test_scope_matrix(scopes, status):
    raw, *_ = await make_key(scopes=scopes)
    async with client(raw) as c:
        assert (await c.post(GEN, json={"prompt": "x"})).status_code == status


def test_key_delivery_resolution():
    assert images_api.key_delivery("") == "both"
    assert images_api.key_delivery(None) == "both"
    assert images_api.key_delivery("images") == "both"
    assert images_api.key_delivery("images:file") == "file"
    assert images_api.key_delivery("chat, images:inline") == "inline"
    assert images_api.key_delivery("chat") is None


async def test_user_without_image_flag_is_403_but_admin_is_ok():
    raw, *_ = await make_key(gen=False)
    admin_raw, *_ = await make_key(gen=False, role="admin")
    async with client(raw) as c:
        assert (await c.post(GEN, json={"prompt": "x"})).status_code == 403
    async with client(admin_raw) as c:
        assert (await c.post(GEN, json={"prompt": "x"})).status_code == 200


async def test_unapproved_preset_is_403_until_granted(sensitive_qwen21):
    raw, *_ = await make_key()
    async with client(raw) as c:
        r = await c.post(GEN, json={"prompt": "x", "preset": "qwen21"})
        assert r.status_code == 403 and r.json()["detail"] == "Bu model için izniniz yok"
    granted, *_ = await make_key(presets="qwen21")
    async with client(granted) as c:
        assert (await c.post(GEN, json={"prompt": "x", "preset": "qwen21"})).status_code == 200


async def test_comfy_offline_is_503():
    app.dependency_overrides[images_router.get_comfy] = lambda: Comfy(False)
    raw, *_ = await make_key()
    async with client(raw) as c:
        r = await c.post(GEN, json={"prompt": "x"})
    assert r.status_code == 503 and r.json()["detail"] == "Görsel motoru (ComfyUI) çalışmıyor"


# --- uretim / teslim ------------------------------------------------------------

async def test_wait_false_returns_queued_id_and_audits_without_leaking_key(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    raw, u, _k = await make_key(scopes="images")
    async with client(raw) as c:
        r = await c.post(GEN, json={"prompt": "kedi", "preset": "zimage"})
    body = r.json()
    assert r.status_code == 200 and body["status"] == "queued" and len(body["id"]) == 32
    async with database.async_session_maker() as s:
        log = (await s.execute(select(AuditLog).where(AuditLog.action == "image_api_job"))).scalar_one()
        row = await s.get(GeneratedImage, body["id"])
    assert log.username == u.username and "ci-key" in log.detail and "preset=zimage" in log.detail
    assert raw not in log.detail
    assert row.chat_id is None and row.user_id == u.id


async def test_wait_true_done_with_inline_preview(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", ok_pipeline())
    await image_jobs.start()
    raw, *_ = await make_key(scopes="images")
    async with client(raw) as c:
        r = await c.post(GEN, json={"prompt": "kedi", "wait": True, "wait_timeout_s": 10})
    b = r.json()
    assert r.status_code == 200 and b["status"] == "done"
    assert (b["seed"], b["preset"], b["title"], b["width"], b["height"]) == (7, "zimage", "Kedi", 2000, 1000)
    assert b["url"] == f"/api/v2/openai/v1/images/{b['id']}/file"
    assert b["preview_url"] == b["url"] + "?variant=preview"
    with Image.open(io.BytesIO(base64.b64decode(b["preview_b64"]))) as im:
        assert im.format == "WEBP" and max(im.size) <= 1024


async def test_wait_query_param_overrides_body(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", ok_pipeline())
    await image_jobs.start()
    raw, *_ = await make_key()
    async with client(raw) as c:
        r = await c.post(GEN + "?wait=true", json={"prompt": "kedi", "wait_timeout_s": 10})
    assert r.json()["status"] == "done"


@pytest.mark.parametrize("scopes,delivery,has_preview", [
    ("images:file", None, False),
    ("images:file", "inline", True),
    ("images:inline", None, True),
    ("images:inline", "file", False),
    ("images", "both", True),
])
async def test_delivery_profile(monkeypatch, scopes, delivery, has_preview):
    monkeypatch.setattr(image_jobs, "run_pipeline", ok_pipeline())
    await image_jobs.start()
    raw, *_ = await make_key(scopes=scopes)
    body = {"prompt": "kedi", "wait": True, "wait_timeout_s": 10}
    if delivery:
        body["delivery"] = delivery
    async with client(raw) as c:
        b = (await c.post(GEN, json=body)).json()
    assert b["status"] == "done" and b["url"] and ("preview_b64" in b) is has_preview


async def test_wait_timeout_returns_running_not_error(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    await image_jobs.start()
    raw, *_ = await make_key()
    async with client(raw) as c:
        r = await c.post(GEN, json={"prompt": "kedi", "wait": True, "wait_timeout_s": 1})
    assert r.status_code == 200
    assert r.json()["status"] == "running" and len(r.json()["id"]) == 32
    await _cancel_and_settle(r.json()["id"])


async def test_pipeline_error_is_reported_in_body(monkeypatch):
    async def boom(spec, *, comfy, on_stage, should_free):
        raise image_pipeline.Blocked()

    monkeypatch.setattr(image_jobs, "run_pipeline", boom)
    await image_jobs.start()
    raw, *_ = await make_key()
    async with client(raw) as c:
        b = (await c.post(GEN, json={"prompt": "x", "wait": True, "wait_timeout_s": 10})).json()
    assert b["status"] == "error" and "engellendi" in b["error"]


async def test_active_job_limit_is_per_key_and_returns_429(monkeypatch):
    monkeypatch.setattr(config, "IMAGE_API_MAX_ACTIVE", 1)
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    await image_jobs.start()
    raw, *_ = await make_key()
    other, *_ = await make_key()
    async with client(raw) as c:
        assert (await c.post(GEN, json={"prompt": "a"})).status_code == 200
        r = await c.post(GEN, json={"prompt": "b"})
        assert r.status_code == 429 and r.headers["retry-after"] == "30"
    async with client(other) as c:
        assert (await c.post(GEN, json={"prompt": "c"})).status_code == 200


# --- isler / dosyalar -------------------------------------------------------------

async def test_job_ownership_404_and_admin_sees_all(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    raw, *_ = await make_key()
    other, *_ = await make_key()
    admin_raw, *_ = await make_key(role="admin")
    async with client(raw) as c:
        jid = (await c.post(GEN, json={"prompt": "kedi"})).json()["id"]
        assert (await c.get(f"/api/v2/openai/v1/images/jobs/{jid}")).status_code == 200
    async with client(other) as c:
        assert (await c.get(f"/api/v2/openai/v1/images/jobs/{jid}")).status_code == 404
        assert (await c.post(f"/api/v2/openai/v1/images/jobs/{jid}/cancel")).status_code == 404
    async with client(admin_raw) as c:
        r = await c.get(f"/api/v2/openai/v1/images/jobs/{jid}")
        assert r.status_code == 200 and r.json()["id"] == jid


async def test_cancel_endpoint(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    await image_jobs.start()
    raw, *_ = await make_key()
    async with client(raw) as c:
        jid = (await c.post(GEN, json={"prompt": "kedi"})).json()["id"]
        r = await c.post(f"/api/v2/openai/v1/images/jobs/{jid}/cancel")
    assert r.status_code == 200 and r.json() == {"cancelled": True}


async def test_file_variants_and_preview_cache(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", ok_pipeline())
    await image_jobs.start()
    raw, *_ = await make_key()
    base = "/api/v2/openai/v1/images"
    async with client(raw) as c:
        jid = (await c.post(GEN, json={"prompt": "kedi", "wait": True, "wait_timeout_s": 10,
                                       "delivery": "file"})).json()["id"]
        full = await c.get(f"{base}/{jid}/file")
        prev = await c.get(f"{base}/{jid}/file?variant=preview")
        thumb = await c.get(f"{base}/{jid}/file?variant=thumb")
        bad = await c.get(f"{base}/{jid}/file?variant=bogus")
    assert full.headers["content-type"] == "image/png" and Image.open(io.BytesIO(full.content)).size == (2000, 1000)
    assert prev.headers["content-type"] == "image/webp"
    assert max(Image.open(io.BytesIO(prev.content)).size) == 1024
    assert thumb.headers["content-type"] == "image/webp" and max(Image.open(io.BytesIO(thumb.content)).size) <= 384
    assert bad.status_code == 422
    async with database.async_session_maker() as s:
        row = await s.get(GeneratedImage, jid)
    assert image_store.resolve(row.file_path).with_suffix(".preview.webp").exists()


async def test_file_of_unfinished_job_is_404(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    raw, *_ = await make_key()
    async with client(raw) as c:
        jid = (await c.post(GEN, json={"prompt": "kedi"})).json()["id"]
        assert (await c.get(f"/api/v2/openai/v1/images/{jid}/file")).status_code == 404


async def test_invalid_body_is_422():
    raw, *_ = await make_key()
    async with client(raw) as c:
        assert (await c.post(GEN, json={"prompt": ""})).status_code == 422
        assert (await c.post(GEN, json={"prompt": "x", "n": 2})).status_code == 422
        assert (await c.post(GEN, json={"prompt": "x", "preset": "dalle"})).status_code == 422
        assert (await c.post(GEN, json={"prompt": "x", "wait_timeout_s": 5000})).status_code == 422


# --- sertlestirme: yaris / girdi dogrulama -----------------------------------------

async def test_concurrent_requests_cannot_exceed_active_limit(monkeypatch):
    # Limit kontrolu ile kayit arasinda await vardi: es zamanli istekler hepsi 0 gorup gecebiliyordu.
    monkeypatch.setattr(config, "IMAGE_API_MAX_ACTIVE", 2)
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    real_enqueue = image_jobs.enqueue

    async def slow_enqueue(**kw):          # DB yazimi yavasken pencere genisler (gercek ortam gibi)
        await asyncio.sleep(0.05)
        return await real_enqueue(**kw)

    monkeypatch.setattr(image_jobs, "enqueue", slow_enqueue)
    await image_jobs.start()
    raw, *_ = await make_key()
    async with client(raw) as c:
        rs = await asyncio.gather(*[c.post(GEN, json={"prompt": f"p{i}"}) for i in range(6)])
    assert sorted(r.status_code for r in rs) == [200, 200, 429, 429, 429, 429]
    async with database.async_session_maker() as s:
        n = (await s.execute(select(GeneratedImage))).scalars().all()
    assert len(n) == 2          # reddedilen istekler kuyruga is BIRAKMAMALI


async def test_finished_job_frees_its_slot(monkeypatch):
    monkeypatch.setattr(config, "IMAGE_API_MAX_ACTIVE", 1)
    monkeypatch.setattr(image_jobs, "run_pipeline", ok_pipeline())
    await image_jobs.start()
    raw, *_ = await make_key()
    async with client(raw) as c:
        first = await c.post(GEN, json={"prompt": "a", "wait": True, "wait_timeout_s": 10})
        second = await c.post(GEN, json={"prompt": "b", "wait": True, "wait_timeout_s": 10})
    assert first.json()["status"] == "done" and second.status_code == 200


async def test_cancelled_job_frees_its_slot(monkeypatch):
    monkeypatch.setattr(config, "IMAGE_API_MAX_ACTIVE", 1)
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    raw, *_ = await make_key()
    async with client(raw) as c:
        jid = (await c.post(GEN, json={"prompt": "a"})).json()["id"]
        assert (await c.post(GEN, json={"prompt": "b"})).status_code == 429
        assert (await c.post(f"/api/v2/openai/v1/images/jobs/{jid}/cancel")).json()["cancelled"] is True
        assert (await c.post(GEN, json={"prompt": "c"})).status_code == 200


@pytest.mark.parametrize("prompt", ["   ", "\n\t", ""])
async def test_blank_prompt_is_rejected(prompt):
    raw, *_ = await make_key()
    async with client(raw) as c:
        assert (await c.post(GEN, json={"prompt": prompt})).status_code == 422
    async with database.async_session_maker() as s:
        assert (await s.execute(select(GeneratedImage))).scalars().all() == []


async def test_prompt_is_stripped_before_queueing(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    raw, *_ = await make_key()
    async with client(raw) as c:
        jid = (await c.post(GEN, json={"prompt": "  kedi  "})).json()["id"]
    async with database.async_session_maker() as s:
        assert (await s.get(GeneratedImage, jid)).user_prompt == "kedi"


async def test_non_bearer_and_garbage_authorization_are_401():
    for h in ({"Authorization": "Basic abc"}, {"Authorization": "Bearer"}, {"Authorization": "Bearer   "},
              {"X-Api-Key": "loc_x"}):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", headers=h) as c:
            assert (await c.post(GEN, json={"prompt": "x"})).status_code == 401


async def test_deleted_owner_key_is_401():
    raw, u, _k = await make_key()
    async with database.async_session_maker() as s:
        await s.execute(ApiKey.__table__.delete())
        await s.commit()
    async with client(raw) as c:
        assert (await c.post(GEN, json={"prompt": "x"})).status_code == 401


# --- sertlestirme: izin zinciri uctan uca (API -> kuyruk -> worker -> pipeline) --------

class RealishComfy:
    """pipeline.run'in gercekten calismasi icin yeterli sahte ComfyUI (gecerli PNG doner)."""
    async def health(self): return True
    async def submit(self, wf, cid): return "p"
    async def wait(self, pid, cid, timeout_s, on_progress=None):
        return [{"filename": "x.png", "subfolder": "", "type": "output"}]
    async def fetch_image(self, ref): return big_png(64, 64)
    async def free(self): pass
    async def interrupt(self): pass


def _real_pipeline(monkeypatch, crafter_choice):
    from contextlib import asynccontextmanager
    from server.services.prompt_crafter import CraftResult

    @asynccontextmanager
    async def no_gate():
        yield

    async def crafter(request, preset, aspect, allow_nsfw, **kw):
        crafter_choice["seen_allowed"] = kw.get("allowed")
        return CraftResult(preset=crafter_choice["preset"], prompt="p", negative="", aspect="1:1", title="T")

    async def run(spec, **kw):
        return await image_pipeline.run(spec, crafter=crafter, gate=no_gate, **kw)

    monkeypatch.setattr(image_jobs, "run_pipeline", run)
    monkeypatch.setattr(image_jobs, "comfy_factory", lambda: RealishComfy())


async def test_auto_job_never_ends_up_on_a_model_the_user_may_not_use(monkeypatch):
    choice = {"preset": "qwen"}                      # uretici hassas modeli secmeye calissa bile
    _real_pipeline(monkeypatch, choice)
    await image_jobs.start()
    raw, *_ = await make_key(presets="qwen")           # yalniz qwen izinli
    async with client(raw) as c:
        b = (await c.post(GEN, json={"prompt": "x", "wait": True, "wait_timeout_s": 10, "skip_craft": False})).json()
    assert b["status"] == "done" and b["preset"] == "qwen"
    assert choice["seen_allowed"] == ("qwen",)


async def test_default_user_cannot_reach_sensitive_models_via_auto_either(monkeypatch, sensitive_qwen21):
    choice = {"preset": "qwen21"}
    _real_pipeline(monkeypatch, choice)
    await image_jobs.start()
    raw, *_ = await make_key()
    async with client(raw) as c:
        b = (await c.post(GEN, json={"prompt": "x", "wait": True, "wait_timeout_s": 10})).json()
    assert b["status"] == "done" and b["preset"] == "zimage"      # varsayilan kumede DEFAULT_PRESET


async def test_skip_craft_with_explicit_allowed_preset_is_honoured(monkeypatch):
    _real_pipeline(monkeypatch, {"preset": "zimage"})
    await image_jobs.start()
    raw, *_ = await make_key(presets="qwen,qwen")
    async with client(raw) as c:
        b = (await c.post(GEN, json={"prompt": "x", "preset": "qwen", "skip_craft": True,
                                     "wait": True, "wait_timeout_s": 10})).json()
    assert b["status"] == "done" and b["preset"] == "qwen"


async def test_permission_revoked_while_queued_is_reported_through_the_api(monkeypatch):
    _real_pipeline(monkeypatch, {"preset": "qwen"})
    raw, u, _k = await make_key(presets="qwen")      # worker henuz yok -> is kuyrukta bekler
    async with client(raw) as c:
        jid = (await c.post(GEN, json={"prompt": "x", "preset": "qwen"})).json()["id"]
        async with database.async_session_maker() as s:
            row = await s.get(User, u.id)
            row.allowed_image_presets = "zimage"        # admin izni geri aldi
            await s.commit()
        await image_jobs.start()
        for _ in range(100):
            j = (await c.get(f"/api/v2/openai/v1/images/jobs/{jid}")).json()
            if j["status"] in ("done", "error", "cancelled"):
                break
            await asyncio.sleep(0.05)
    assert j["status"] == "error" and j["error"] == "Bu model için izniniz kaldırıldı"


async def test_failed_job_frees_slot_and_reports_error_body(monkeypatch):
    monkeypatch.setattr(config, "IMAGE_API_MAX_ACTIVE", 1)

    async def boom(spec, *, comfy, on_stage, should_free):
        raise RuntimeError("gpu patladi")

    monkeypatch.setattr(image_jobs, "run_pipeline", boom)
    await image_jobs.start()
    raw, *_ = await make_key()
    async with client(raw) as c:
        b = (await c.post(GEN, json={"prompt": "x", "wait": True, "wait_timeout_s": 10})).json()
        assert b["status"] == "error" and "gpu patladi" in b["error"]
        assert (await c.post(GEN, json={"prompt": "y"})).status_code == 200      # slot serbest


async def test_video_rows_are_invisible_to_the_api():
    raw, user, *_ = await make_key()
    rel, thumb, w, h = image_store.save_video(user.id, "vid1", b"MP4", big_png(64, 64))
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(id="vid1", user_id=user.id, status="done", mode="video", preset="ltx25",
                             duration_s=5, user_prompt="x", file_path=rel, thumb_path=thumb, width=w, height=h))
        await s.commit()
    base = "/api/v2/openai/v1/images"
    async with client(raw) as c:
        assert (await c.get(f"{base}/jobs/vid1")).status_code == 404
        assert (await c.post(f"{base}/jobs/vid1/cancel")).status_code == 404
        for v in ("full", "preview", "thumb"):
            assert (await c.get(f"{base}/vid1/file?variant={v}")).status_code == 404
