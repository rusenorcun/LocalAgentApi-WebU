import asyncio
import io

import pytest
from PIL import Image
from sqlalchemy import select

from server import database
from server.database import AuditLog, GeneratedImage, User
from server.services import image_jobs, image_pipeline


def png():
    buf = io.BytesIO()
    Image.new("RGB", (64, 64)).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
async def user_id():
    async with database.async_session_maker() as s:
        u = User(username="mehmet", pass_hash="x")
        s.add(u)
        await s.commit()
        return u.id


@pytest.fixture(autouse=True)
async def _jobs(monkeypatch):
    image_jobs._reset_for_tests()
    monkeypatch.setattr(image_jobs, "comfy_factory", lambda: object())
    yield
    await image_jobs.stop()
    image_jobs._reset_for_tests()


async def make_admin(user_id):
    async with database.async_session_maker() as s:
        (await s.get(User, user_id)).role = "admin"
        await s.commit()


async def wait_status(job_id, statuses=("done", "error", "cancelled"), timeout=3.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        async with database.async_session_maker() as s:
            row = await s.get(GeneratedImage, job_id)
            if row.status in statuses:
                return row
        await asyncio.sleep(0.02)
    raise AssertionError("is bitmedi")


async def test_success_saves_file_and_metadata(monkeypatch, user_id):
    async def fake_run(spec, *, comfy, on_stage, should_free):
        on_stage("rendering", 0.5)
        return image_pipeline.JobResult(preset="zimage", quality=spec.quality, title="Kedi",
                                        final_prompt="a cat", negative="", seed=9,
                                        width=64, height=64, workflow={"1": {}}, png=png())

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="kedi", quality="fast")
    row = await wait_status(jid)
    assert (row.status, row.preset, row.seed, row.title, row.final_prompt) == ("done", "zimage", 9, "Kedi", "a cat")
    assert row.file_path.endswith(".png") and row.thumb_path.endswith(".webp")
    assert row.elapsed_ms is not None and image_jobs.progress(jid) is None


async def test_blocked_marks_error_and_audits(monkeypatch, user_id):
    async def fake_run(spec, **kw):
        raise image_pipeline.Blocked()

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    row = await wait_status(jid)
    assert row.status == "error" and "engellendi" in row.error
    async with database.async_session_maker() as s:
        actions = (await s.execute(select(AuditLog.action))).scalars().all()
    assert "image_blocked" in actions


async def test_cancel_queued_job_without_worker(user_id):
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    assert await image_jobs.cancel(jid) is True
    row = await wait_status(jid)
    assert row.status == "cancelled"


async def test_cancel_running_job(monkeypatch, user_id):
    started = asyncio.Event()

    async def slow_run(spec, **kw):
        started.set()
        await asyncio.sleep(10)

    monkeypatch.setattr(image_jobs, "run_pipeline", slow_run)
    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    await asyncio.wait_for(started.wait(), 2)
    assert await image_jobs.cancel(jid) is True
    row = await wait_status(jid)
    assert row.status == "cancelled"


async def test_spec_is_rebuilt_from_row(monkeypatch, user_id):
    seen = {}

    async def fake_run(spec, **kw):
        seen["spec"] = spec
        raise image_pipeline.ComfyError("offline")

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    await image_jobs.start()
    from server.services.image_presets import LoraRef
    await make_admin(user_id)
    jid = await image_jobs.enqueue(user_id=user_id, request="r", preset="qwen", quality="max",
                                   aspect="16:9", seed=5, loras=[LoraRef("a.safetensors", 0.5)],
                                   allow_nsfw=True, skip_craft=True, negative="ugly")
    row = await wait_status(jid)
    s = seen["spec"]
    assert (s.preset, s.quality, s.aspect, s.seed, s.allow_nsfw, s.skip_craft, s.negative) == \
        ("qwen", "max", "16:9", 5, True, True, "ugly")
    assert s.loras == [LoraRef("a.safetensors", 0.5)]
    assert row.status == "error" and row.error == "offline"


async def test_cancel_twice_on_running_job(monkeypatch, user_id):
    """cancel() called twice on running job ends 'cancelled' (second cancel return value unspecified)"""
    started = asyncio.Event()

    async def slow_run(spec, **kw):
        started.set()
        await asyncio.sleep(10)

    monkeypatch.setattr(image_jobs, "run_pipeline", slow_run)
    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    await asyncio.wait_for(started.wait(), 2)
    assert await image_jobs.cancel(jid) is True
    await image_jobs.cancel(jid)  # Second cancel: return value unspecified
    row = await wait_status(jid)
    assert row.status == "cancelled"


async def test_cancel_after_finished_leaves_done(monkeypatch, user_id):
    """cancel() after job finished returns False and leaves 'done' intact"""
    async def fast_run(spec, *, comfy, on_stage, should_free):
        return image_pipeline.JobResult(preset="z", quality=spec.quality, title="Test",
                                        final_prompt="test", negative="", seed=1,
                                        width=64, height=64, workflow={}, png=png())

    monkeypatch.setattr(image_jobs, "run_pipeline", fast_run)
    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    row = await wait_status(jid)
    assert row.status == "done"
    assert await image_jobs.cancel(jid) is False
    async with database.async_session_maker() as s:
        row2 = await s.get(GeneratedImage, jid)
    assert row2.status == "done"


async def test_cancel_requested_flag_consumed(monkeypatch, user_id):
    """_process consumes _cancel_requested flag set before it starts -> row 'cancelled'"""
    run_called = []

    async def fake_run(spec, **kw):
        run_called.append(True)
        return image_pipeline.JobResult(preset="z", quality=spec.quality, title="Test",
                                        final_prompt="test", negative="", seed=1,
                                        width=64, height=64, workflow={}, png=png())

    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    # Pre-set the flag before _process checks it (simulates cancel() arriving in the tiny window)
    image_jobs._cancel_requested.add(jid)

    # Call _process directly with fake run_pipeline
    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    await image_jobs._process(jid)

    # Verify: row cancelled, flag consumed, pipeline never called
    async with database.async_session_maker() as s:
        row = await s.get(GeneratedImage, jid)
    assert row.status == "cancelled"
    assert jid not in image_jobs._cancel_requested
    assert len(run_called) == 0
    assert image_jobs.progress(jid) is None


async def test_audit_raising_logs_and_marks_error(monkeypatch, user_id):
    """audit raising -> row 'error' (blocked message) and worker processes next job"""
    async def fake_run_blocked(spec, **kw):
        raise image_pipeline.Blocked()

    async def fake_run_success(spec, *, comfy, on_stage, should_free):
        return image_pipeline.JobResult(preset="z", quality=spec.quality, title="OK",
                                        final_prompt="ok", negative="", seed=1,
                                        width=64, height=64, workflow={}, png=png())

    # Mock audit to raise
    async def failing_audit(*args, **kwargs):
        raise RuntimeError("audit db error")

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run_blocked)
    await image_jobs.start()
    jid1 = await image_jobs.enqueue(user_id=user_id, request="x")

    # Monkeypatch audit after first job is queued
    from server import auth_v2
    original_audit = auth_v2.audit
    monkeypatch.setattr(auth_v2, "audit", failing_audit)

    row1 = await wait_status(jid1)
    assert row1.status == "error" and "engellendi" in row1.error

    # Now the worker should still be alive; test with a success job
    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run_success)
    monkeypatch.setattr(auth_v2, "audit", original_audit)
    jid2 = await image_jobs.enqueue(user_id=user_id, request="y")
    row2 = await wait_status(jid2)
    assert row2.status == "done"


async def test_run_pipeline_exception_then_second_job_succeeds(monkeypatch, user_id):
    """exception from run_pipeline (non-Comfy) -> 'error', then second job 'done'"""
    async def failing_run(spec, **kw):
        raise ValueError("something broke")

    async def success_run(spec, *, comfy, on_stage, should_free):
        return image_pipeline.JobResult(preset="z", quality=spec.quality, title="OK",
                                        final_prompt="ok", negative="", seed=1,
                                        width=64, height=64, workflow={}, png=png())

    monkeypatch.setattr(image_jobs, "run_pipeline", failing_run)
    await image_jobs.start()
    jid1 = await image_jobs.enqueue(user_id=user_id, request="x")
    row1 = await wait_status(jid1)
    assert row1.status == "error" and "something broke" in row1.error

    # Worker should survive and process next job
    monkeypatch.setattr(image_jobs, "run_pipeline", success_run)
    jid2 = await image_jobs.enqueue(user_id=user_id, request="y")
    row2 = await wait_status(jid2)
    assert row2.status == "done"


async def test_cancel_on_running_state_sets_flag(user_id):
    """cancel() on 'running' row with no task sets _cancel_requested and returns True"""
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    # Manually set row to running (simulates dequeue but no task yet)
    async with database.async_session_maker() as s:
        row = await s.get(GeneratedImage, jid)
        row.status = "running"
        await s.commit()

    # Cancel on running state with no task -> sets flag, returns True
    assert await image_jobs.cancel(jid) is True
    assert jid in image_jobs._cancel_requested


async def test_cancel_inner_task_before_first_step(monkeypatch, user_id):
    """cancel inner task before first step -> row 'cancelled', run_pipeline never called, no leak"""
    run_called = []

    async def slow_run(spec, **kw):
        run_called.append(True)
        await asyncio.sleep(10)

    # Monkeypatch asyncio.create_task to immediately cancel the pipeline task
    real_create_task = asyncio.create_task
    def create_task_with_cancel(coro):
        # Check if this is the pipeline-phase coroutine
        if hasattr(coro, "__qualname__") and "run_pipeline_phase" in coro.__qualname__:
            task = real_create_task(coro)
            task.cancel()  # Cancel before it runs
            return task
        else:
            return real_create_task(coro)

    monkeypatch.setattr("asyncio.create_task", create_task_with_cancel)
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_run)

    # Call _process directly
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    await image_jobs._process(jid)

    # Verify: row cancelled, pipeline never called, no leaks
    async with database.async_session_maker() as s:
        row = await s.get(GeneratedImage, jid)
    assert row.status == "cancelled"
    assert len(run_called) == 0
    assert image_jobs.progress(jid) is None
    assert jid not in image_jobs._running
    assert jid not in image_jobs._cancel_requested


async def test_audit_called_on_blocked_then_logs_if_raises(monkeypatch, user_id):
    """audit is actually called for Blocked; if it raises, row is 'error' with blocked message"""
    audit_calls = []

    async def fake_run(spec, **kw):
        raise image_pipeline.Blocked()

    async def tracking_audit(*args, **kwargs):
        audit_calls.append({"args": args, "kwargs": kwargs})
        raise RuntimeError("audit error")

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    from server import auth_v2
    monkeypatch.setattr(auth_v2, "audit", tracking_audit)

    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    row = await wait_status(jid)
    assert row.status == "error" and "engellendi" in row.error
    assert len(audit_calls) == 1
    assert audit_calls[0]["args"][0] == "image_blocked"


async def test_comfy_error_with_engellendi_text_does_not_trigger_audit(monkeypatch, user_id):
    """ComfyError('... engellendi ...') should NOT trigger image_blocked audit"""
    audit_calls = []

    async def fake_run(spec, **kw):
        raise image_pipeline.ComfyError("ComfyUI engellendi hata")

    async def tracking_audit(*args, **kwargs):
        audit_calls.append({"args": args, "kwargs": kwargs})

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    from server import auth_v2
    monkeypatch.setattr(auth_v2, "audit", tracking_audit)

    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    row = await wait_status(jid)
    assert row.status == "error" and "engellendi" in row.error
    assert len(audit_calls) == 0  # No audit should be called


class FakeComfy:
    def __init__(self):
        self.free_calls = 0

    async def free(self):
        self.free_calls += 1


async def test_comfy_freed_after_cancelled_queued_job_was_last(monkeypatch, user_id):
    """A calisirken B kuyrukta iptal edilir; B son (bayat) id ise ComfyUI yine serbest birakilir"""
    comfy = FakeComfy()
    monkeypatch.setattr(image_jobs, "comfy_factory", lambda: comfy)
    started, release = asyncio.Event(), asyncio.Event()

    async def fake_run(spec, *, comfy, on_stage, should_free):
        started.set()
        await release.wait()
        # A bittiginde kuyrukta bayat B id'si var: should_free False doner (free cagrilmaz)
        assert should_free() is False
        return image_pipeline.JobResult(preset="z", quality=spec.quality, title="A",
                                        final_prompt="a", negative="", seed=1,
                                        width=64, height=64, workflow={}, png=png())

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    await image_jobs.start()
    a = await image_jobs.enqueue(user_id=user_id, request="a")
    await asyncio.wait_for(started.wait(), 2)
    b = await image_jobs.enqueue(user_id=user_id, request="b")
    assert await image_jobs.cancel(b) is True
    release.set()
    assert (await wait_status(a)).status == "done"
    await asyncio.wait_for(image_jobs._q().join(), 2)
    assert (await wait_status(b)).status == "cancelled"
    assert comfy.free_calls == 1


async def test_stale_cancelled_job_free_failure_is_swallowed(monkeypatch, user_id):
    class BrokenComfy:
        async def free(self):
            raise RuntimeError("comfy kapali")

    monkeypatch.setattr(image_jobs, "comfy_factory", lambda: BrokenComfy())
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    assert await image_jobs.cancel(jid) is True
    # Kuyruktaki id'yi worker yerine dogrudan isle (kuyruk bu id'yi hala tutuyor)
    image_jobs._q().get_nowait()
    await image_jobs._process(jid)
    assert image_jobs.progress(jid) is None


async def test_stale_job_with_more_queued_does_not_free(monkeypatch, user_id):
    comfy = FakeComfy()
    monkeypatch.setattr(image_jobs, "comfy_factory", lambda: comfy)
    j1 = await image_jobs.enqueue(user_id=user_id, request="x")
    await image_jobs.enqueue(user_id=user_id, request="y")
    assert await image_jobs.cancel(j1) is True
    image_jobs._q().get_nowait()  # j1 kuyruktan cikti, j2 hala bekliyor
    await image_jobs._process(j1)
    assert comfy.free_calls == 0


async def test_worker_passes_allowed_presets_from_user(monkeypatch, user_id):
    seen = {}

    async def fake_run(spec, *, comfy, on_stage, should_free):
        seen["allowed"] = spec.allowed_presets
        return image_pipeline.JobResult(preset="zimage", quality=spec.quality, title="K",
                                        final_prompt="p", negative="", seed=1, width=64,
                                        height=64, workflow={}, png=png())

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="kedi")
    await wait_status(jid)
    assert seen["allowed"] == ("zimage", "qwen", "qwen21", "juggernaut")   # varsayilan kume


async def test_permission_revoked_while_queued_errors(monkeypatch, user_id):
    called = []

    async def fake_run(spec, **kw):
        called.append(spec)
        raise AssertionError("calismamali")

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    jid = await image_jobs.enqueue(user_id=user_id, request="x", preset="qwen")  # worker henuz yok
    async with database.async_session_maker() as s:
        u = await s.get(User, user_id)
        u.allowed_image_presets = "zimage"        # admin izni geri aldi
        await s.commit()
    await image_jobs.start()
    row = await wait_status(jid)
    assert row.status == "error" and row.error == "Bu model için izniniz kaldırıldı"
    assert called == []


async def test_user_with_no_models_errors(monkeypatch, user_id):
    async def fake_run(spec, **kw):
        raise AssertionError("calismamali")

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    async with database.async_session_maker() as s:
        u = await s.get(User, user_id)
        u.allowed_image_presets = ""
        await s.commit()
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    await image_jobs.start()
    row = await wait_status(jid)
    assert row.status == "error" and row.error == "Hiçbir model için izniniz yok"


# ── Duzenleme isleri ──────────────────────────────────────────────────────────
from server.database import ImageUpload  # noqa: E402
from server.services import image_store  # noqa: E402


async def _done_image(user_id, job_id="src1"):
    rel_png, rel_thumb, w, h = image_store.save(user_id, job_id, png())
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(id=job_id, user_id=user_id, status="done", quality="fast",
                             user_prompt="kaynak", file_path=rel_png, thumb_path=rel_thumb,
                             width=w, height=h))
        await s.commit()
    return job_id


async def _upload(user_id, up_id="up1"):
    rel, w, h = image_store.save_upload(user_id, up_id, png())
    async with database.async_session_maker() as s:
        s.add(ImageUpload(id=up_id, user_id=user_id, file_path=rel, width=w, height=h))
        await s.commit()
    return up_id


def _edit_result(spec):
    return image_pipeline.JobResult(preset="qwen21", quality=spec.quality, title="Düzenleme",
                                    final_prompt="Make it red.", negative="", seed=3,
                                    width=64, height=64, workflow={"1": {}}, png=png())


async def test_edit_job_loads_sources_and_records_lineage(monkeypatch, user_id):
    seen = {}

    async def fake_run(spec, **kw):
        seen["spec"] = spec
        return _edit_result(spec)

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    src = await _done_image(user_id)
    await make_admin(user_id)
    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="kırmızı yap", quality="fast",
                                   mode="edit", allow_nsfw=True,
                                   sources=[{"kind": "image", "id": src}])
    row = await wait_status(jid)
    assert row.status == "done" and row.mode == "edit" and row.parent_id == src
    assert row.preset == "qwen21"
    spec = seen["spec"]
    assert spec.mode == "edit" and len(spec.sources) == 1 and spec.sources[0][:4] == b"\x89PNG"
    assert spec.allow_nsfw is True  # kendi uretimini duzenlerken mevcut izin gecerli


async def test_edit_job_with_upload_forces_nsfw_off(monkeypatch, user_id):
    seen = {}

    async def fake_run(spec, **kw):
        seen["spec"] = spec
        return _edit_result(spec)

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    up = await _upload(user_id)
    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="x", mode="edit", allow_nsfw=True,
                                   sources=[{"kind": "upload", "id": up}])
    row = await wait_status(jid)
    assert row.status == "done" and row.nsfw is False and row.parent_id is None
    assert seen["spec"].allow_nsfw is False


async def test_edit_job_with_foreign_or_missing_source_errors(monkeypatch, user_id):
    called = []

    async def fake_run(spec, **kw):
        called.append(1)
        return _edit_result(spec)

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    async with database.async_session_maker() as s:
        other = User(username="baskasi", pass_hash="x")
        s.add(other)
        await s.commit()
        other_id = other.id
    foreign = await _done_image(other_id, "foreign1")
    await image_jobs.start()
    j1 = await image_jobs.enqueue(user_id=user_id, request="x", mode="edit",
                                  sources=[{"kind": "image", "id": foreign}])
    j2 = await image_jobs.enqueue(user_id=user_id, request="x", mode="edit",
                                  sources=[{"kind": "upload", "id": "yok"}])
    for j in (j1, j2):
        row = await wait_status(j)
        assert row.status == "error" and "bulunamadı" in row.error
    assert called == []


# ── Video isleri ──────────────────────────────────────────────────────────────
def _video_result(spec):
    return image_pipeline.JobResult(preset="ltx25", quality=spec.quality, title="Klip",
                                    final_prompt="A cat runs.", negative="", seed=4, width=64, height=64,
                                    workflow={"1": {}}, png=png(), video=b"MP4", duration_s=spec.duration_s)


@pytest.fixture
async def video_env(monkeypatch, user_id):
    """Yalniz video izni olan kullanici + yakalanan spec'ler."""
    specs = []

    async def fake_run(spec, **kw):
        specs.append(spec)
        return _video_result(spec)

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    await _grant(user_id, "ltx25")
    return specs


async def _grant(user_id, presets):
    async with database.async_session_maker() as s:
        u = await s.get(User, user_id)
        u.can_generate_images, u.allowed_image_presets = True, presets
        await s.commit()


async def test_video_only_user_can_run_video_and_result_is_saved(video_env, user_id):
    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="kedi", mode="video", quality="fast",
                                   aspect="9:16", duration_s=10)
    row = await wait_status(jid)
    assert (row.status, row.mode, row.preset, row.duration_s, row.aspect) == ("done", "video", "ltx25", 10, "9:16")
    assert row.file_path.endswith(".mp4") and row.thumb_path.endswith(".webp")
    assert image_store.resolve(row.file_path).read_bytes() == b"MP4"
    assert (video_env[0].mode, video_env[0].duration_s, video_env[0].sources) == ("video", 10, [])
    # ayni kullanici gorsel uretemez
    jid = await image_jobs.enqueue(user_id=user_id, request="kedi")
    assert (await wait_status(jid)).error == "Hiçbir model için izniniz yok"


async def test_video_without_permission_errors(video_env, user_id):
    await _grant(user_id, "zimage")
    await image_jobs.start()
    row = await wait_status(await image_jobs.enqueue(user_id=user_id, request="x", mode="video"))
    assert row.status == "error" and row.error == "Video modeli için izniniz yok" and video_env == []


async def test_video_from_upload_drops_aspect_and_nsfw(video_env, user_id):
    up = await _upload(user_id)
    await image_jobs.start()
    row = await wait_status(await image_jobs.enqueue(
        user_id=user_id, request="x", mode="video", aspect="1:1", allow_nsfw=True,
        sources=[{"kind": "upload", "id": up}]))
    assert row.status == "done" and row.aspect is None and row.nsfw is False and row.duration_s == 5
    assert video_env[0].allow_nsfw is False and len(video_env[0].sources) == 1


async def test_video_row_cannot_be_a_source(video_env, user_id):
    await _grant(user_id, None)
    await image_jobs.start()
    vid = await image_jobs.enqueue(user_id=user_id, request="x", mode="video")
    assert (await wait_status(vid)).status == "done"
    for mode in ("video", "edit"):
        row = await wait_status(await image_jobs.enqueue(
            user_id=user_id, request="y", mode=mode, sources=[{"kind": "image", "id": vid}]))
        assert row.status == "error" and "Kaynak görsel" in row.error
    assert len(video_env) == 1


async def test_image_job_has_no_duration(user_id):
    jid = await image_jobs.enqueue(user_id=user_id, request="x", duration_s=5)
    async with database.async_session_maker() as s:
        assert (await s.get(GeneratedImage, jid)).duration_s is None


async def test_video_from_edited_upload_keeps_nsfw_off(video_env, user_id):
    """Yuklenen fotograf -> duzenleme -> video zincirinde de yetiskin icerik kapali kalir."""
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(id="edited", user_id=user_id, status="done", mode="edit", user_prompt="x",
                             source_json='[{"kind": "upload", "id": "u1"}]'))
        s.add(GeneratedImage(id="twice", user_id=user_id, status="done", mode="edit", user_prompt="x",
                             source_json='[{"kind": "image", "id": "edited"}]'))
        s.add(GeneratedImage(id="own", user_id=user_id, status="done", user_prompt="x"))
        await s.commit()
    for source, expected in (("edited", False), ("twice", False), ("own", True)):
        jid = await image_jobs.enqueue(user_id=user_id, request="x", mode="video", allow_nsfw=True,
                                       sources=[{"kind": "image", "id": source}])
        async with database.async_session_maker() as s:
            assert (await s.get(GeneratedImage, jid)).nsfw is expected
