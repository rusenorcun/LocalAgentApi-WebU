"""Gorsel uretim kuyrugu: tek worker (tek GPU), isler DB'de kayitli.

Ilerleme (asama + yuzde) bellekte tutulur; kalici durum generated_images
tablosundadir. Sunucu yeniden baslarsa yarim isler init_db'de 'error' olur.
"""
import asyncio
import json
import logging
import time
import uuid
from dataclasses import asdict
from datetime import datetime, timezone

from .. import database
from ..database import GeneratedImage, ImageUpload, User
from ..safety import permissions
from . import image_pipeline, image_store
from .comfy_client import ComfyClient, ComfyError
from .image_presets import EDIT_PRESET, LoraRef
from .video_presets import DEFAULT_DURATION, VIDEO_PRESET, VIDEO_QUALITIES

log = logging.getLogger(__name__)

# Testlerde degistirilir
run_pipeline = image_pipeline.run
comfy_factory = ComfyClient

_queue: asyncio.Queue | None = None
_progress: dict[str, dict] = {}
_running: dict[str, asyncio.Task] = {}
_cancel_requested: set[str] = set()
_worker: asyncio.Task | None = None
_job_task: asyncio.Task | None = None


def _q() -> asyncio.Queue:
    global _queue
    if _queue is None:
        _queue = asyncio.Queue()
    return _queue


def _reset_for_tests() -> None:
    global _queue, _worker, _job_task
    _queue, _worker, _job_task = None, None, None
    _progress.clear()
    _running.clear()
    _cancel_requested.clear()


async def start() -> None:
    global _worker
    if _worker is None or _worker.done():
        _worker = asyncio.create_task(_worker_loop(), name="image-jobs-worker")


async def stop() -> None:
    global _worker, _job_task
    for task in list(_running.values()):
        task.cancel()
    if _running:
        await asyncio.gather(*_running.values(), return_exceptions=True)
    if _job_task is not None:
        _job_task.cancel()
        try:
            await _job_task
        except BaseException:
            pass
        _job_task = None
    if _worker is not None:
        _worker.cancel()
        try:
            await _worker
        except BaseException:  # noqa: BLE001
            pass
        _worker = None


async def _lineage(refs: list[dict]) -> tuple[bool, tuple[str, ...]]:
    """Kaynak zinciri (onceki duzenlemeler dahil): (yuklenmis fotografa dayaniyor mu, istemler).

    Zincirde silinmis bir kayit varsa kokeni bilinemez: yuklenmis sayilir."""
    pending, seen, from_upload, texts = list(refs), set(), False, []
    async with database.async_session_maker() as s:
        while pending:
            ref = pending.pop()
            if ref.get("kind") == "upload":
                from_upload = True
                continue
            if ref.get("id") in seen:
                continue
            seen.add(ref.get("id"))
            row = await s.get(GeneratedImage, ref.get("id"))
            if row is None:
                from_upload = True
                continue
            texts += [t for t in (row.user_prompt, row.final_prompt) if t]
            pending.extend(json.loads(row.source_json or "[]"))
    return from_upload, tuple(texts)


async def enqueue(*, user_id: int, request: str, preset: str = "auto", quality: str = "quality",
                  aspect: str | None = None, seed: int | None = None,
                  loras: list[LoraRef] | None = None, allow_nsfw: bool = False,
                  skip_craft: bool = False, negative: str | None = None,
                  chat_id: str | None = None, mode: str = "generate",
                  sources: list[dict] | None = None, duration_s: int | None = None) -> str:
    """sources (edit/video): [{"kind": "image"|"upload", "id": ...}] — sahiplik cagiran tarafta dogrulanir."""
    job_id = uuid.uuid4().hex
    sources = list(sources or [])
    if mode == "edit":
        preset, aspect = EDIT_PRESET, None
    if mode == "video":
        preset, duration_s = VIDEO_PRESET, duration_s or DEFAULT_DURATION
        if quality not in VIDEO_QUALITIES:
            quality = "quality"
        if sources:
            aspect = None                # en-boy ilk kareden gelir
    else:
        duration_s = None
    # Disaridan yuklenen gorsellerde (gercek kisilerin fotograflari olabilir) NSFW her zaman kapali.
    # Yuklenen fotograf once duzenlenip sonra yeniden islense de kural gecerli kalir.
    if allow_nsfw and sources and (await _lineage(sources))[0]:
        allow_nsfw = False
    parent_id = next((x["id"] for x in sources if x.get("kind") == "image"), None)
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(
            id=job_id, user_id=user_id, chat_id=chat_id, status="queued",
            preset=None if preset == "auto" else preset, quality=quality, aspect=aspect,
            user_prompt=request, seed=seed, negative_prompt=negative,
            loras_json=json.dumps([asdict(x) for x in (loras or [])]),
            nsfw=allow_nsfw, skip_craft=skip_craft, mode=mode,
            source_json=json.dumps(sources) if sources else None, parent_id=parent_id,
            duration_s=duration_s,
        ))
        await s.commit()
    _progress[job_id] = {"stage": "queued", "progress": None}
    await _q().put(job_id)
    return job_id


def progress(job_id: str) -> dict | None:
    return _progress.get(job_id)


async def cancel(job_id: str) -> bool:
    # _process inner task'i kaydettiyse onu iptal et
    task = _running.get(job_id)
    if task is not None:
        task.cancel()
        return True
    # Task yok, DB durumunu kontrol et
    async with database.async_session_maker() as s:
        row = await s.get(GeneratedImage, job_id)
        if row is None:
            return False
        # Terminal durumlar iptal edilemez
        if row.status in ("done", "error", "cancelled"):
            return False
        # Queued: iptal ve kaydet
        if row.status == "queued":
            row.status, row.error = "cancelled", "İptal edildi"
            row.finished_at = datetime.now(timezone.utc)
            await s.commit()
            _progress.pop(job_id, None)
            return True
        # Running: DB okumasi sirasinda _process inner task'i eklemis olabilir
        if row.status == "running":
            # Yaris: DB okumasindan sonra _running'i tekrar kontrol et (task bu arada kaydolmus olabilir)
            task = _running.get(job_id)
            if task is not None:
                task.cancel()
                return True
            # Task hala yoksa, iptal bayragi ayarla
            _cancel_requested.add(job_id)
            return True
    return False


async def _load_sources(s, user_id: int, refs: list[dict]) -> list[bytes]:
    """Kaynak referanslarini (yalniz bu kullaniciya ait) PNG baytlarina cevirir."""
    out = []
    for ref in refs:
        if ref.get("kind") == "image":
            src = await s.get(GeneratedImage, ref.get("id"))
            ok = (src is not None and src.user_id == user_id and src.status == "done"
                  and src.mode != "video")
            rel = src.file_path if ok else None
        elif ref.get("kind") == "upload":
            src = await s.get(ImageUpload, ref.get("id"))
            rel = src.file_path if src is not None and src.user_id == user_id else None
        else:
            rel = None
        if not rel:
            raise LookupError("Kaynak görsel bulunamadı (silinmiş olabilir)")
        try:
            out.append(await asyncio.to_thread(image_store.read_png, rel))
        except (OSError, ValueError):
            raise LookupError("Kaynak görsel okunamadı")
    if not out:
        raise LookupError("Düzenlenecek kaynak görsel yok")
    return out


async def _worker_loop() -> None:
    global _job_task
    while True:
        job_id = await _q().get()
        _job_task = asyncio.create_task(_process(job_id))
        try:
            await asyncio.wait({_job_task})
        finally:
            _q().task_done()
            _job_task = None


async def _process(job_id: str) -> None:
    # DB'den spec yukle ve 'running' ile isaretle (pipeline oncesi iptal edilebilir)
    async with database.async_session_maker() as s:
        row = await s.get(GeneratedImage, job_id)
        if row is None or row.status != "queued":
            _progress.pop(job_id, None)
            _cancel_requested.discard(job_id)
            # Bayat id kuyrugun sonuncusuysa onceki is should_free=False gormus olabilir:
            # ComfyUI bellekte kalmasin diye en iyi caba serbest birak.
            if _q().empty():
                try:
                    await comfy_factory().free()
                except Exception:  # noqa: BLE001
                    log.warning("Bayat is sonrasi ComfyUI free basarisiz: %s", job_id,
                                exc_info=True)
            return
        row.status = "running"
        await s.commit()
        user = await s.get(User, row.user_id)
        allowed = permissions.allowed_presets(user) if user is not None else ()
        mode = row.mode or "generate"
        denied = None
        if not permissions.can_generate(user):
            denied = "Görsel üretim yetkiniz yok"
        elif mode == "video":
            if user is None or not permissions.can_use_video(user):
                denied = "Video modeli için izniniz yok"
        elif not allowed:
            denied = "Hiçbir model için izniniz yok"
        elif row.preset and row.preset not in allowed:
            denied = "Bu model için izniniz kaldırıldı"
        source_refs = json.loads(row.source_json or "[]")
        sources: list[bytes] = []
        if (mode == "edit" or (mode == "video" and source_refs)) and not denied:
            try:
                sources = await _load_sources(s, row.user_id, source_refs)
            except LookupError as e:
                denied = str(e)
        from_upload, source_texts = await _lineage(source_refs)
        spec = image_pipeline.JobSpec(
            request=row.user_prompt, preset=row.preset or "auto", quality=row.quality,
            aspect=row.aspect, seed=row.seed,
            loras=[LoraRef(**x) for x in json.loads(row.loras_json or "[]")],
            # Rol is calisirken yeniden okunur: kuyruktayken adminligi alinan kullanici yararlanamaz.
            allow_nsfw=bool(row.nsfw) and permissions.can_nsfw(user) and not from_upload,
            from_upload=from_upload, source_texts=source_texts,
            skip_craft=bool(row.skip_craft),
            negative=row.negative_prompt, allowed_presets=allowed, mode=mode, sources=sources,
            duration_s=row.duration_s or DEFAULT_DURATION,
        )
        user_id = row.user_id

    # Pipeline fazi zamanlamasi ve kurulumu
    t0 = time.monotonic()

    # Inner task olusturulmadan once iptal istegi var mi kontrol et
    if job_id in _cancel_requested:
        _cancel_requested.discard(job_id)
        status, error, result, paths, blocked = "cancelled", "İptal edildi", None, None, False
    elif denied:
        status, error, result, paths, blocked = "error", denied, None, None, False
    else:
        # Pipeline fazi (iptal edilebilir via _running[job_id] = pipe)
        status = "error"
        error = None
        result = None
        paths = None
        blocked = False

        def on_stage(stage: str, p: float | None) -> None:
            _progress[job_id] = {"stage": stage, "progress": p}

        async def run_pipeline_phase():
            nonlocal result, paths, blocked
            try:
                result = await run_pipeline(spec, comfy=comfy_factory(), on_stage=on_stage,
                                            should_free=lambda: _q().empty())
                if result.video is not None:
                    paths = image_store.save_video(user_id, job_id, result.video, result.png)
                else:
                    paths = image_store.save(user_id, job_id, result.png)
                return "done", None, False
            except image_pipeline.Blocked as e:
                return "error", str(e), e.code
            except asyncio.CancelledError:
                return "cancelled", "İptal edildi", False
            except ComfyError as e:
                return "error", str(e), False
            except Exception as e:  # noqa: BLE001
                log.exception("Gorsel isi basarisiz: %s", job_id)
                return "error", f"Beklenmeyen hata: {e}", False

        pipe = asyncio.create_task(run_pipeline_phase())
        _running[job_id] = pipe
        try:
            status, error, blocked = await pipe
        except asyncio.CancelledError:
            # Dis iptal de (kapanisa kadar) absorbe edilir: write_final tamamlansin
            status, error, blocked = "cancelled", "İptal edildi", False
        finally:
            _running.pop(job_id, None)

        # Engellenen hatalar icin audit (iptal edilemez)
        if blocked:
            from ..auth_v2 import audit
            try:
                await audit("image_blocked", user_id=user_id, detail=f"{blocked}: {spec.request[:300]}")
            except Exception:  # noqa: BLE001
                log.warning("Audit 'image_blocked' basarisiz", exc_info=True)

    # Iptal edilemez faz: son DB yazimi, tam hata yonetimiyle
    elapsed_ms = int((time.monotonic() - t0) * 1000)

    async def write_final():
        async with database.async_session_maker() as s:
            row = await s.get(GeneratedImage, job_id)
            if row is None:
                log.warning("Gorsel satiri silinmis: %s", job_id)
                if paths is not None:
                    try:
                        image_store.delete(paths[0], paths[1])
                    except Exception:  # noqa: BLE001
                        log.warning("Gorsel dosyalari silinemiyor: %s", job_id, exc_info=True)
                return
            row.status, row.error = status, error
            row.elapsed_ms = elapsed_ms
            row.finished_at = datetime.now(timezone.utc)
            if result is not None:
                row.preset, row.quality, row.title = result.preset, result.quality, result.title
                row.final_prompt, row.negative_prompt = result.final_prompt, result.negative
                row.seed = result.seed
                if result.duration_s is not None:
                    row.duration_s = result.duration_s
                row.workflow_json = json.dumps(result.workflow)
            if paths is not None:
                row.file_path, row.thumb_path, row.width, row.height = paths
            # progress terminal durumdan once temizlenir: durum bitince progress() None olmali
            _progress.pop(job_id, None)
            await s.commit()

    try:
        await write_final()
    except Exception:  # noqa: BLE001
        log.warning("Gorsel yazma basarisiz (ilk deneme): %s", job_id, exc_info=True)
        # En iyi caba: yeni oturumda tekrar dene
        try:
            async with database.async_session_maker() as s:
                row = await s.get(GeneratedImage, job_id)
                if row is not None and row.status not in ("done", "error", "cancelled"):
                    row.status = "error"
                    row.error = "Kayıt güncellenemedi"
                    row.finished_at = datetime.now(timezone.utc)
                    row.elapsed_ms = elapsed_ms
                    await s.commit()
        except Exception:  # noqa: BLE001
            log.error("Gorsel satiri update edilemiyor (retry): %s", job_id, exc_info=True)

    _progress.pop(job_id, None)
    _cancel_requested.discard(job_id)
