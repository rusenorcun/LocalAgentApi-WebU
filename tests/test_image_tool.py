import asyncio

import pytest

from server import database
from server.database import User
from server.services import image_jobs
from server.tools import image_tool
from server.services.windowing import _content_with_attachments
from server.tools import REGISTRY
from server.tools.context import tool_context


@pytest.fixture(autouse=True)
def _reset_tool_context():
    # Testler arasi ContextVar sizmasin.
    token = tool_context.set(None)
    yield
    tool_context.reset(token)


class FakeComfy:
    def __init__(self, healthy=True):
        self.healthy = healthy

    async def health(self):
        return self.healthy


async def make_user(**kw):
    async with database.async_session_maker() as s:
        u = User(username=kw.pop("username", "t"), pass_hash="x", **kw)
        s.add(u)
        await s.commit()
        return u


async def test_tool_registered_with_schema():
    spec = REGISTRY["generate_image"]
    assert spec.parameters["required"] == ["request"]
    assert spec.parameters["properties"]["preset"]["enum"] == ["auto", "zimage", "qwen", "qwen21", "juggernaut"]


async def test_tool_without_context_refuses():
    tool_context.set(None)
    assert "yalnızca sohbet" in await REGISTRY["generate_image"].run({"request": "kedi"})


async def test_tool_without_permission_refuses():
    u = await make_user(username="nope", can_generate_images=False)
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    assert "kapalı" in await REGISTRY["generate_image"].run({"request": "kedi"})


async def test_tool_enqueues_and_returns_image_ref(monkeypatch):
    seen = {}

    async def fake_enqueue(**kw):
        seen.update(kw)
        return "job123"

    monkeypatch.setattr(image_jobs, "enqueue", fake_enqueue)
    monkeypatch.setattr(image_tool, "comfy_factory", lambda: FakeComfy())
    u = await make_user(username="ok", role="admin")
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    res = await REGISTRY["generate_image"].run(
        {"request": "yağmurlu sokak", "preset": "zimage", "aspect": "bogus"})
    assert res["images"] == [{"job_id": "job123", "title": "yağmurlu sokak"}]
    assert (seen["preset"], seen["aspect"], seen["allow_nsfw"], seen["chat_id"]) == ("zimage", None, True, "c1")


async def test_tool_refuses_when_comfy_offline(monkeypatch):
    calls = []

    async def fake_enqueue(**kw):
        calls.append(kw)
        return "job123"

    monkeypatch.setattr(image_jobs, "enqueue", fake_enqueue)
    monkeypatch.setattr(image_tool, "comfy_factory", lambda: FakeComfy(healthy=False))
    u = await make_user(username="off", can_generate_images=True)
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    res = await REGISTRY["generate_image"].run({"request": "kedi"})
    assert res == ("Görsel motoru (ComfyUI) şu an çalışmıyor; kullanıcıya görsel "
                   "üretilemediğini söyle.")
    assert calls == []


async def test_tool_context_is_task_isolated():
    # Gorev olusturulmadan ONCE set edilen deger gorevin kopyasinda gorunur;
    # gorevin icindeki set/reset ana baglami etkilemez.
    tool_context.set({"user_id": 7, "chat_id": "cX"})

    async def child():
        seen = tool_context.get()
        tool_context.set(None)
        return seen

    seen = await asyncio.create_task(child())
    assert seen == {"user_id": 7, "chat_id": "cX"}
    assert tool_context.get() == {"user_id": 7, "chat_id": "cX"}
    tool_context.set(None)
    assert "yalnızca sohbet" in await REGISTRY["generate_image"].run({"request": "kedi"})


def test_windowing_renders_generated_image_attachment_compactly():
    m = {"content": "İşte görsel.", "attachments": [
        {"type": "generated_image", "job_id": "j", "name": "Yağmurlu sokak"}]}
    assert _content_with_attachments(m) == "İşte görsel.\n\n[Üretilen görsel: Yağmurlu sokak | id: j]"


async def test_tool_refuses_unapproved_preset_but_allows_auto(monkeypatch):
    calls = []

    async def fake_enqueue(**kw):
        calls.append(kw)
        return "job9"

    monkeypatch.setattr(image_jobs, "enqueue", fake_enqueue)
    monkeypatch.setattr(image_tool, "comfy_factory", lambda: FakeComfy())
    u = await make_user(username="lim", can_generate_images=True, allowed_image_presets="zimage")
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    res = await REGISTRY["generate_image"].run({"request": "kedi", "preset": "qwen"})
    assert "izni yok" in res and calls == []
    res = await REGISTRY["generate_image"].run({"request": "kedi", "preset": "auto"})
    assert res["images"][0]["job_id"] == "job9" and len(calls) == 1


async def test_tool_with_no_models_refuses_auto(monkeypatch):
    monkeypatch.setattr(image_tool, "comfy_factory", lambda: FakeComfy())
    u = await make_user(username="none", can_generate_images=True, allowed_image_presets="")
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    assert "izni yok" in await REGISTRY["generate_image"].run({"request": "kedi"})


# --- edit_image ---------------------------------------------------------------

async def _add_image(user_id, chat_id="c1", status="done", job_id=None):
    from server.database import GeneratedImage
    import uuid
    jid = job_id or uuid.uuid4().hex
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(id=jid, user_id=user_id, chat_id=chat_id, status=status,
                             user_prompt="kedi"))
        await s.commit()
    return jid


def _capture_enqueue(monkeypatch):
    calls = []

    async def fake_enqueue(**kw):
        calls.append(kw)
        return "edit1"

    monkeypatch.setattr(image_jobs, "enqueue", fake_enqueue)
    monkeypatch.setattr(image_tool, "comfy_factory", lambda: FakeComfy())
    return calls


async def test_edit_tool_registered():
    spec = REGISTRY["edit_image"]
    assert spec.parameters["required"] == ["instruction"]
    assert set(spec.parameters["properties"]) == {"instruction", "image_id", "quality"}


async def test_edit_defaults_to_latest_image_in_chat(monkeypatch):
    import asyncio as _a
    calls = _capture_enqueue(monkeypatch)
    u = await make_user(username="ed1", can_generate_images=True)
    await _add_image(u.id)
    await _a.sleep(1.1)  # created_at saniye hassasiyetinde
    latest = await _add_image(u.id)
    await _add_image(u.id, chat_id="other")
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    res = await REGISTRY["edit_image"].run({"instruction": "mavi yap"})
    assert res["images"] == [{"job_id": "edit1", "title": "mavi yap"}]
    kw = calls[0]
    assert (kw["mode"], kw["sources"], kw["chat_id"], kw["quality"]) == (
        "edit", [{"kind": "image", "id": latest}], "c1", "quality")


async def test_edit_uses_explicit_id_and_checks_owner(monkeypatch):
    calls = _capture_enqueue(monkeypatch)
    u = await make_user(username="ed2", can_generate_images=True)
    other = await make_user(username="ed3", can_generate_images=True)
    mine = await _add_image(u.id)
    theirs = await _add_image(other.id)
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    assert "bulunamadı" in await REGISTRY["edit_image"].run(
        {"instruction": "x", "image_id": theirs})
    assert calls == []
    await REGISTRY["edit_image"].run({"instruction": "x", "image_id": mine, "quality": "max"})
    assert calls[0]["sources"] == [{"kind": "image", "id": mine}]
    assert calls[0]["quality"] == "max"


async def test_edit_ignores_failed_images_and_reports_missing(monkeypatch):
    calls = _capture_enqueue(monkeypatch)
    u = await make_user(username="ed4", can_generate_images=True)
    await _add_image(u.id, status="error")
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    assert "Düzenlenecek görsel yok" in await REGISTRY["edit_image"].run({"instruction": "x"})
    assert calls == []


async def test_edit_prefers_attached_photo(monkeypatch, tmp_path):
    import io
    from PIL import Image
    from server.database import ImageUpload
    calls = _capture_enqueue(monkeypatch)
    u = await make_user(username="ed5", can_generate_images=True)
    await _add_image(u.id)
    buf = io.BytesIO()
    Image.new("RGB", (128, 96), "red").save(buf, "JPEG")
    photo = tmp_path / "original_foto.jpg"
    photo.write_bytes(buf.getvalue())
    tool_context.set({"user_id": u.id, "chat_id": "c1", "attached_image_path": str(photo)})
    await REGISTRY["edit_image"].run({"instruction": "arka planı gece yap"})
    src = calls[0]["sources"][0]
    assert src["kind"] == "upload"
    async with database.async_session_maker() as s:
        up = await s.get(ImageUpload, src["id"])
    assert up is not None and up.user_id == u.id and (up.width, up.height) == (128, 96)


async def test_edit_requires_edit_preset_permission(monkeypatch):
    calls = _capture_enqueue(monkeypatch)
    u = await make_user(username="ed6", can_generate_images=True, allowed_image_presets="zimage")
    await _add_image(u.id)
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    assert "izni yok" in await REGISTRY["edit_image"].run({"instruction": "x"})
    assert calls == []


def test_windowing_marks_editable_photo():
    m = {"content": "bunu düzenle", "attachments": [
        {"name": "foto.jpg", "text": "", "num_images": 0, "edit_source": True}]}
    assert "edit_image ile düzenlenebilir" in _content_with_attachments(m)


# --- generate_video -------------------------------------------------------------

async def _add_video(user_id, chat_id="c1"):
    from server.database import GeneratedImage
    jid = await _add_image(user_id, chat_id)
    async with database.async_session_maker() as s:
        (await s.get(GeneratedImage, jid)).mode = "video"
        await s.commit()
    return jid


async def test_video_tool_from_text(monkeypatch):
    calls = _capture_enqueue(monkeypatch)
    assert set(REGISTRY["generate_video"].parameters["properties"]) == {
        "request", "aspect", "duration_s", "from_image", "image_id"}
    u = await make_user(username="v1", can_generate_images=True, allowed_image_presets="ltx25")
    await _add_image(u.id)
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    res = await REGISTRY["generate_video"].run({"request": "koşan kedi", "aspect": "9:16", "duration_s": "8"})
    assert res["images"] == [{"job_id": "edit1", "title": "koşan kedi", "media": "video"}]
    assert "dakika" in res["text"]
    kw = calls[0]
    assert (kw["mode"], kw["duration_s"], kw["aspect"], kw["sources"], kw["chat_id"]) == (
        "video", 10, "9:16", [], "c1")
    await REGISTRY["generate_video"].run({"request": "x", "duration_s": "uzun", "from_image": "false"})
    assert calls[1]["duration_s"] == 5 and calls[1]["sources"] == []


async def test_video_tool_permission_and_offline(monkeypatch):
    calls = _capture_enqueue(monkeypatch)
    run = REGISTRY["generate_video"].run
    tool_context.set(None)
    assert "yalnızca sohbet" in await run({"request": "x"})
    u = await make_user(username="v2", can_generate_images=True, allowed_image_presets="zimage")
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    assert "izni yok" in await run({"request": "x"})
    ok = await make_user(username="v3", can_generate_images=True)
    tool_context.set({"user_id": ok.id, "chat_id": "c1"})
    monkeypatch.setattr(image_tool, "comfy_factory", lambda: FakeComfy(healthy=False))
    assert "çalışmıyor" in await run({"request": "x"})
    assert calls == []


async def test_video_tool_source_resolution_skips_and_refuses_videos(monkeypatch):
    from sqlalchemy import select
    from server.database import AuditLog
    calls = _capture_enqueue(monkeypatch)
    u = await make_user(username="v4", can_generate_images=True)
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    vid = await _add_video(u.id)
    assert "Videoya dönüştürülecek görsel yok" in await REGISTRY["generate_video"].run(
        {"request": "x", "from_image": True})
    assert "Düzenlenecek görsel yok" in await REGISTRY["edit_image"].run({"instruction": "x"})
    for tool, args in (("generate_video", {"request": "x"}), ("edit_image", {"instruction": "x"})):
        assert "bir video" in await REGISTRY[tool].run({**args, "image_id": vid})
    assert calls == []
    img = await _add_image(u.id)
    await REGISTRY["generate_video"].run({"request": "x", "from_image": True})
    await REGISTRY["generate_video"].run({"request": "x", "image_id": img})   # kimlik tek basina yeter
    assert [c["sources"] for c in calls] == [[{"kind": "image", "id": img}]] * 2
    async with database.async_session_maker() as s:
        logs = (await s.execute(select(AuditLog.detail).where(AuditLog.action == "video_from_image"))).scalars().all()
    assert logs == [f"chat image:{img}"] * 2


async def test_video_tool_prefers_attached_photo(monkeypatch, tmp_path):
    from PIL import Image
    calls = _capture_enqueue(monkeypatch)
    u = await make_user(username="v5", can_generate_images=True)
    await _add_image(u.id)
    photo = tmp_path / "f.jpg"
    Image.new("RGB", (128, 96), "red").save(photo, "JPEG")
    tool_context.set({"user_id": u.id, "chat_id": "c1", "attached_image_path": str(photo)})
    await REGISTRY["generate_video"].run({"request": "x", "from_image": True})
    assert calls[0]["sources"][0]["kind"] == "upload"


def test_windowing_labels_generated_video():
    m = {"content": "Hazırlanıyor.", "attachments": [
        {"type": "generated_image", "job_id": "j", "name": "Kedi", "media": "video"}]}
    assert _content_with_attachments(m) == "Hazırlanıyor.\n\n[Üretilen video: Kedi | id: j]"
