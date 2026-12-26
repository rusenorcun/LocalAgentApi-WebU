"""Tek gorsel isinin uctan uca akisi:
safety -> prompt uretici -> safety -> model_gate.image() -> ComfyUI (OOM'da ayni
kalitede bir kez daha, sonra bir alt kalite) -> (kuyruk bossa) /free."""
import asyncio
import io
import logging
import random
import uuid
from dataclasses import dataclass, field
from typing import Callable

from PIL import Image

from ..safety import policy
from ..safety.policy import Blocked
from . import model_gate, prompt_crafter, workflow_builder
from .comfy_client import ComfyClient, ComfyError, ComfyOOM, is_video_ref
from .image_presets import (DEFAULT_PRESET, EDIT_PRESET, PRESETS, QUALITIES, LoraRef,
                            edit_target_size, target_size)
from .video_presets import (DEFAULT_DURATION, MAX_VIDEO_SOURCES, VIDEO_PRESET, VIDEO_PRESETS,
                            frame_count, video_size, video_size_for_source)

log = logging.getLogger(__name__)


@dataclass
class JobSpec:
    request: str
    preset: str = "auto"
    quality: str = "quality"
    aspect: str | None = None
    seed: int | None = None
    loras: list[LoraRef] = field(default_factory=list)
    allow_nsfw: bool = False          # admin ve yuklenen fotografa dayanmiyor
    from_upload: bool = False         # kaynak zincirinde yuklenmis fotograf var
    source_texts: tuple[str, ...] = ()  # kaynak gorsellerin istemleri (guvenlik denetimi icin)
    skip_craft: bool = False
    negative: str | None = None
    allowed_presets: tuple[str, ...] | None = None
    mode: str = "generate"            # "generate" | "edit" | "video"
    # edit: kaynak PNG'ler (ilki = ana kaynak); video: 0 ya da 1 kaynak (ilk kare)
    sources: list[bytes] = field(default_factory=list)
    duration_s: int = DEFAULT_DURATION  # yalniz video


@dataclass
class JobResult:
    preset: str
    quality: str
    title: str
    final_prompt: str
    negative: str
    seed: int
    width: int
    height: int
    workflow: dict
    png: bytes                        # video: kapak karesi
    video: bytes | None = None        # MP4 (yalniz mode="video")
    duration_s: int | None = None


def attempt_plan(quality: str) -> list[str]:
    idx = QUALITIES.index(quality)
    plan = [quality, quality]
    if idx > 0:
        plan.append(QUALITIES[idx - 1])
    return plan


StageFn = Callable[[str, float | None], None]


def _safety(spec: JobSpec) -> dict:
    """Istekle birlikte denetlenecek baglam: kaynaklarin istemleri ve LoRA adlari."""
    return {"allow_adult": spec.allow_nsfw, "from_upload": spec.from_upload,
            "context": (*spec.source_texts, *(x.name for x in spec.loras))}


async def run(spec: JobSpec, *, comfy: ComfyClient, on_stage: StageFn = lambda s, p: None,
              should_free: Callable[[], bool] = lambda: True,
              crafter=None, gate=None, edit_crafter=None, video_crafter=None) -> JobResult:
    gate = gate or (model_gate.video if spec.mode == "video" else model_gate.image)
    # Kesin redler (terim listesi) model yuklenmeden, ComfyUI kapali olsa da verilir.
    policy.precheck(spec.request, **_safety(spec))
    # ComfyUI kapaliysa yardimci model yuklenmeden hemen hata ver.
    if not await comfy.health():
        raise ComfyError("Görsel motoru (ComfyUI) çalışmıyor")
    on_stage("prompt", None)
    verdict = await policy.check_request(spec.request, **_safety(spec))

    if spec.mode == "edit":
        return await _run_edit(spec, comfy=comfy, on_stage=on_stage, gate=gate, verdict=verdict,
                               edit_crafter=edit_crafter or prompt_crafter.craft_edit)
    if spec.mode == "video":
        return await _run_video(spec, comfy=comfy, on_stage=on_stage, gate=gate, verdict=verdict,
                                video_crafter=video_crafter or prompt_crafter.craft_video)

    crafter = crafter or prompt_crafter.craft
    allowed = spec.allowed_presets
    if spec.skip_craft:
        cr = prompt_crafter.fallback(spec.request, spec.preset, spec.aspect,
                                     spec.allow_nsfw, spec.negative, allowed=allowed)
    else:
        extra = {} if allowed is None else {"allowed": allowed}
        cr = await crafter(spec.request, spec.preset, spec.aspect, spec.allow_nsfw, **extra)
    if allowed is not None and cr.preset not in allowed:
        cr.preset = DEFAULT_PRESET if DEFAULT_PRESET in allowed else allowed[0]
    policy.check_prompt(cr.prompt, blocked=cr.blocked, verdict=verdict, **_safety(spec))

    preset = PRESETS[cr.preset]
    seed = spec.seed if spec.seed is not None else random.randint(0, 2**31 - 1)

    def make(quality: str):
        width, height = target_size(preset, quality, cr.aspect)
        wf = workflow_builder.build(preset, quality, cr.prompt, cr.negative,
                                    width, height, seed, spec.loras)
        return wf, width, height

    on_stage("waiting_gpu", None)
    async with gate():
        try:
            return await _render(spec, comfy, on_stage, preset, cr, seed, make)
        finally:
            if should_free():
                await comfy.free()


async def _run_edit(spec: JobSpec, *, comfy: ComfyClient, on_stage: StageFn, gate,
                    verdict, edit_crafter) -> JobResult:
    if not spec.sources:
        raise ComfyError("Düzenlenecek kaynak görsel yok")
    if spec.allowed_presets is not None and EDIT_PRESET not in spec.allowed_presets:
        raise ComfyError("Düzenleme modeli için izniniz yok")
    if spec.skip_craft:
        cr = prompt_crafter.fallback_edit(spec.request)
    else:
        cr = await edit_crafter(spec.request, spec.allow_nsfw)
    policy.check_prompt(cr.prompt, blocked=cr.blocked, verdict=verdict, **_safety(spec))

    preset = PRESETS[EDIT_PRESET]
    with Image.open(io.BytesIO(spec.sources[0])) as im:
        src_w, src_h = im.size
    seed = spec.seed if spec.seed is not None else random.randint(0, 2**31 - 1)
    names: list[str] = []

    def make(quality: str):
        width, height = edit_target_size(src_w, src_h, quality)
        wf = workflow_builder.build_edit(preset, cr.prompt, names, width, height, seed, spec.loras)
        return wf, width, height

    on_stage("waiting_gpu", None)
    async with gate():
        try:
            tag = uuid.uuid4().hex[:12]
            for i, data in enumerate(spec.sources):
                names.append(await comfy.upload_image(data, f"edit_{tag}_{i + 1}.png"))
            return await _render(spec, comfy, on_stage, preset, cr, seed, make)
        finally:
            for name in names:
                comfy.discard_input(name)
            # Ardisik duzenlemelerde bellek birikimi ComfyUI'yi cokertti (Faz 0): her zaman bosalt.
            await comfy.free()


async def _run_video(spec: JobSpec, *, comfy: ComfyClient, on_stage: StageFn, gate,
                     verdict, video_crafter) -> JobResult:
    if len(spec.sources) > MAX_VIDEO_SOURCES:
        raise ComfyError("Video için en fazla bir kaynak görsel kullanılabilir")
    source = spec.sources[0] if spec.sources else None
    if spec.skip_craft:
        cr = prompt_crafter.fallback_video(spec.request, spec.aspect)
    else:
        cr = await video_crafter(spec.request, spec.aspect, spec.duration_s, spec.allow_nsfw,
                                 source is not None)
    policy.check_prompt(cr.prompt, blocked=cr.blocked, verdict=verdict, **_safety(spec))

    preset = VIDEO_PRESETS[VIDEO_PRESET]
    src_size = None
    if source is not None:
        with Image.open(io.BytesIO(source)) as im:
            src_size = im.size
    seed = spec.seed if spec.seed is not None else random.randint(0, 2**31 - 1)
    frames = frame_count(spec.duration_s)
    name: str | None = None

    def make(quality: str):
        width, height = (video_size_for_source(*src_size, quality) if src_size
                         else video_size(quality, cr.aspect))
        wf = workflow_builder.build_video(preset, cr.prompt, cr.negative, width, height,
                                          frames, seed, name)
        return wf, width, height

    on_stage("waiting_gpu", None)
    async with gate():
        try:
            if source is not None:
                name = await comfy.upload_image(source, f"video_{uuid.uuid4().hex[:12]}.png")
            return await _render(spec, comfy, on_stage, preset, cr, seed, make)
        finally:
            if name:
                comfy.discard_input(name)
            # Video modeli tek basina VRAM'i doldurur: kuyrukta is olsa da her zaman bosalt.
            await comfy.free()


async def _fetch_video(comfy: ComfyClient, refs: list[dict]) -> tuple[bytes, bytes]:
    """(mp4, kapak PNG). Iki ciktinin history'deki sirasi garanti degil: uzantiya gore secilir."""
    movie = next((r for r in refs if is_video_ref(r)), None)
    poster = next((r for r in refs if str(r.get("filename") or "").lower().endswith(".png")), None)
    try:
        if movie is None or poster is None:
            raise ComfyError("ComfyUI video çıktısı üretmedi")
        return await comfy.fetch_image(movie), await comfy.fetch_image(poster)
    finally:   # indirme yarida kalsa/iptal edilse de ComfyUI'de kopya birakma
        for ref in refs:
            comfy.discard_output(ref)


async def _render(spec: JobSpec, comfy: ComfyClient, on_stage: StageFn, preset, cr, seed: int,
                  make) -> JobResult:
    client_id = uuid.uuid4().hex
    last_err: Exception | None = None
    for quality in attempt_plan(spec.quality):
        wf, width, height = make(quality)
        on_stage("rendering", 0.0)
        try:
            pid = await comfy.submit(wf, client_id)
            refs = await comfy.wait(
                pid, client_id, preset.timeout_s,
                on_progress=lambda v, m, node: on_stage("rendering", v / m),
            )
        except ComfyOOM as e:
            last_err = e
            log.warning("ComfyUI OOM (%s/%s): %s", preset.key, quality, e)
            await comfy.free()
            continue
        except TimeoutError:
            await comfy.interrupt()
            log.warning("ComfyUI zaman asimi (%s/%s): %d sn", preset.key, quality, preset.timeout_s)
            raise ComfyError(f"Zaman aşımı: görsel motoru işi {preset.timeout_s} sn içinde bitiremedi. "
                             "Bu hata içerik filtresiyle ilgili değil; tekrar deneyin.")
        except asyncio.CancelledError:
            await comfy.interrupt()
            raise
        video = None
        if spec.mode == "video":
            video, png = await _fetch_video(comfy, refs)
            discard = None
        else:
            png = await comfy.fetch_image(refs[-1])
            # Gorsel data/images'a kaydedilecek; ComfyUI'deki kopyalari birakma.
            discard = getattr(comfy, "discard_output", None)
        if discard is not None:
            for ref in refs:
                discard(ref)
        return JobResult(preset=preset.key, quality=quality, title=cr.title,
                         final_prompt=cr.prompt, negative=cr.negative, seed=seed,
                         width=width, height=height, workflow=wf, png=png, video=video,
                         duration_s=spec.duration_s if video is not None else None)
    raise ComfyError(f"VRAM yetmedi: {last_err}")
