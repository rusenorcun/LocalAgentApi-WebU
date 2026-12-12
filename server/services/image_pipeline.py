"""Tek gorsel isinin uctan uca akisi:
guard -> prompt uretici -> guard -> model_gate.image() -> ComfyUI (OOM'da ayni
kalitede bir kez daha, sonra bir alt kalite) -> (kuyruk bossa) /free."""
import asyncio
import io
import logging
import random
import uuid
from dataclasses import dataclass, field
from typing import Callable

from PIL import Image

from . import image_guard, model_gate, prompt_crafter, workflow_builder
from .comfy_client import ComfyClient, ComfyError, ComfyOOM
from .image_presets import (DEFAULT_PRESET, EDIT_PRESET, PRESETS, QUALITIES, LoraRef,
                            edit_target_size, target_size)

log = logging.getLogger(__name__)


class Blocked(Exception):
    pass


@dataclass
class JobSpec:
    request: str
    preset: str = "auto"
    quality: str = "quality"
    aspect: str | None = None
    seed: int | None = None
    loras: list[LoraRef] = field(default_factory=list)
    allow_nsfw: bool = False
    skip_craft: bool = False
    negative: str | None = None
    allowed_presets: tuple[str, ...] | None = None
    mode: str = "generate"            # "generate" | "edit"
    sources: list[bytes] = field(default_factory=list)  # edit: kaynak PNG'ler (ilki = ana kaynak)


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
    png: bytes


def attempt_plan(quality: str) -> list[str]:
    idx = QUALITIES.index(quality)
    plan = [quality, quality]
    if idx > 0:
        plan.append(QUALITIES[idx - 1])
    return plan


StageFn = Callable[[str, float | None], None]


async def run(spec: JobSpec, *, comfy: ComfyClient, on_stage: StageFn = lambda s, p: None,
              should_free: Callable[[], bool] = lambda: True,
              crafter=None, gate=None, edit_crafter=None) -> JobResult:
    gate = gate or model_gate.image
    if image_guard.is_blocked(spec.request):
        raise Blocked()

    # ComfyUI kapaliysa prompt uretici modeli yuklenmeden hemen hata ver.
    if not await comfy.health():
        raise ComfyError("Görsel motoru (ComfyUI) çalışmıyor")

    if spec.mode == "edit":
        return await _run_edit(spec, comfy=comfy, on_stage=on_stage, gate=gate,
                               edit_crafter=edit_crafter or prompt_crafter.craft_edit)

    crafter = crafter or prompt_crafter.craft
    on_stage("prompt", None)
    allowed = spec.allowed_presets
    if spec.skip_craft:
        cr = prompt_crafter.fallback(spec.request, spec.preset, spec.aspect,
                                     spec.allow_nsfw, spec.negative, allowed=allowed)
    else:
        extra = {} if allowed is None else {"allowed": allowed}
        cr = await crafter(spec.request, spec.preset, spec.aspect, spec.allow_nsfw, **extra)
    if allowed is not None and cr.preset not in allowed:
        cr.preset = DEFAULT_PRESET if DEFAULT_PRESET in allowed else allowed[0]
    if cr.blocked or image_guard.is_blocked(cr.prompt):
        raise Blocked()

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
                    edit_crafter) -> JobResult:
    if not spec.sources:
        raise ComfyError("Düzenlenecek kaynak görsel yok")
    if spec.allowed_presets is not None and EDIT_PRESET not in spec.allowed_presets:
        raise ComfyError("Düzenleme modeli için izniniz yok")
    on_stage("prompt", None)
    if spec.skip_craft:
        cr = prompt_crafter.fallback_edit(spec.request)
    else:
        cr = await edit_crafter(spec.request, spec.allow_nsfw)
    if cr.blocked or image_guard.is_blocked(cr.prompt):
        raise Blocked()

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
            raise ComfyError(f"Zaman aşımı ({preset.timeout_s} sn)")
        except asyncio.CancelledError:
            await comfy.interrupt()
            raise
        png = await comfy.fetch_image(refs[-1])
        # Gorsel data/images'a kaydedilecek; ComfyUI'deki kopyalari birakma.
        discard = getattr(comfy, "discard_output", None)
        if discard is not None:
            for ref in refs:
                discard(ref)
        return JobResult(preset=preset.key, quality=quality, title=cr.title,
                         final_prompt=cr.prompt, negative=cr.negative, seed=seed,
                         width=width, height=height, workflow=wf, png=png)
    raise ComfyError(f"VRAM yetmedi: {last_err}")
