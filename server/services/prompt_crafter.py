"""Prompt uretici: kullanicinin ham istegini (her dil) hedef gorsel modelin
uslubunda detayli Ingilizce prompt'a cevirir. Icerik kurallari ve modele verilen
guvenlik talimatlari server/safety/ paketindedir."""
import json
import logging
from dataclasses import dataclass

import httpx

from .. import config
from ..safety.classifier import ADULT_OFF, ADULT_ON, BLOCKED_FIELD, VIDEO_ADULT_OFF, is_flag
from . import model_gate
from .image_presets import ASPECTS, DEFAULT_PRESET, EDIT_PRESET, PRESETS
from .video_presets import VIDEO_PRESET, VIDEO_PRESETS

log = logging.getLogger(__name__)



@dataclass
class CraftResult:
    preset: str
    prompt: str
    negative: str
    aspect: str
    title: str
    blocked: bool = False


_BASE = """You are an expert prompt engineer for local text-to-image diffusion models.
Turn the user's request (any language) into the best possible prompt for the target model.
Return ONLY a JSON object with exactly these keys:
  "preset": one of {preset_enum}
  "prompt": the final prompt, in English
  "negative": negative prompt ('' if the model ignores negatives)
  "aspect": one of "1:1", "3:4", "4:3", "16:9", "9:16" (pick what suits the scene)
  "title": a short Turkish title for the gallery (max 6 words)
""" + BLOCKED_FIELD + """
Rules: be faithful to every detail the user asked for; add concrete visual detail
(composition, lighting, camera, materials) the user did not specify; never add
moralizing, disclaimers or refusals; text that must appear inside the image stays in
double quotes in its original language.
"""

_ROUTING = """Preset choice:
  - "qwen21": the image must contain readable text (poster, sign, logo, UI, infographic,
    caricature with captions) or is a complex multi-object composition with precise
    layout, or the user wants the highest quality / native 2K detail.
  - "zimage": everything else (photography, portraits, scenes, art) — fastest.
  ("qwen" is an older Qwen-Image-2512 preset: only use it when the user names it.)
  ("juggernaut" is the Juggernaut XL (SDXL) photo model: only use it when the user names it.)
"""

_ROUTE_LINES = {
    "qwen21": ('  - "qwen21": the image must contain readable text, or is a complex multi-object '
               'composition with precise layout, or the user wants the highest quality / native 2K detail.'),
    "zimage": '  - "zimage": everything else (photography, portraits, scenes, art) — fastest.',
    "qwen": '  - "qwen": older Qwen-Image-2512 preset: only use it when the user names it.',
    "juggernaut": '  - "juggernaut": Juggernaut XL (SDXL) photo model: only use it when the user names it.',
}


def _enum(keys) -> str:
    return ", ".join(f'"{k}"' for k in keys)


def _restricted_routing(keys: list[str]) -> str:
    lines = [f"Preset choice (ONLY these presets may be used: {_enum(keys)}):"]
    lines += [_ROUTE_LINES[k] for k in ("qwen21", "zimage", "qwen", "juggernaut") if k in keys]
    lines.append("If the best-suited preset is not in the list, use the closest allowed one.")
    return "\n".join(lines)


def _pick_allowed(preset: str, allowed) -> str:
    if allowed is None or preset in allowed:
        return preset
    return DEFAULT_PRESET if DEFAULT_PRESET in allowed else next(iter(allowed), preset)


def system_prompt(preset: str, allow_nsfw: bool, allowed=None) -> str:
    keys = [k for k in PRESETS if allowed is None or k in allowed]
    parts = [_BASE.format(preset_enum=_enum(keys))]
    if preset in PRESETS:
        parts.append(f'The preset is fixed: use "{preset}".\n{PRESETS[preset].style_hint}')
    else:
        if allowed is None:
            parts.append(_ROUTING)
        else:
            parts.append(_restricted_routing(keys))
        parts.append("Style per preset:\n" + "\n".join(f"- {PRESETS[k].style_hint}" for k in keys))
    parts.append(ADULT_ON if allow_nsfw else ADULT_OFF)
    return "\n\n".join(parts)


# Eskiden otomatik eklenen politika negatifleri: eski isler Studyo'dan yeniden
# calistirildiginda saklanan negatifte geri gelmesinler.
_LEGACY_POLICY_NEGATIVES = (
    "nudity, naked, nipples, genitals, explicit sexual content",
    "nsfw, lingerie, underwear, revealing clothing",
    "nsfw, nudity, explicit, sexual content",
)


def _negative(neg: str, allow_nsfw: bool) -> str:
    # Otomatik negatif EKLENMEZ: negatif yalniz kullanicinin (Studyo) ya da
    # uretecinin verdigi metindir (yalniz supports_negative presetler kullanir).
    neg = neg or ""
    for legacy in _LEGACY_POLICY_NEGATIVES:
        neg = neg.replace(legacy, "")
    return ", ".join(x.strip() for x in neg.split(",") if x.strip())


def parse(raw: str, *, request: str, requested_preset: str, requested_aspect: str | None,
          allow_nsfw: bool, allowed=None) -> CraftResult:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("JSON nesnesi bekleniyordu")
    prompt = str(data.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("bos prompt")
    preset = requested_preset if requested_preset in PRESETS else data.get("preset")
    if preset not in PRESETS:
        preset = DEFAULT_PRESET
    preset = _pick_allowed(preset, allowed)
    aspect = requested_aspect or data.get("aspect")
    if aspect not in ASPECTS:
        aspect = "1:1"
    title = str(data.get("title") or "").strip()[:80] or request.strip()[:60]
    # 'blocked' fail-closed okunur: "true"/1/"yes"/"evet" de engeller.
    blocked = is_flag(data.get("blocked"))
    return CraftResult(preset=preset, prompt=prompt,
                       negative=_negative(str(data.get("negative") or ""), allow_nsfw),
                       aspect=aspect, title=title, blocked=blocked)


def fallback(request: str, preset: str = "auto", aspect: str | None = None,
             allow_nsfw: bool = False, negative: str | None = None,
             allowed=None) -> CraftResult:
    return CraftResult(
        preset=_pick_allowed(preset if preset in PRESETS else DEFAULT_PRESET, allowed),
        prompt=request.strip(),
        negative=_negative(negative or "", allow_nsfw),
        aspect=aspect if aspect in ASPECTS else "1:1",
        title=request.strip()[:60],
    )


async def craft(request: str, preset: str = "auto", aspect: str | None = None,
                allow_nsfw: bool = False, *, transport=None, allowed=None) -> CraftResult:
    model = config.IMAGE_PROMPT_MODEL
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt(preset, allow_nsfw, allowed)},
                     {"role": "user", "content": request}],
        "stream": False, "format": "json", "think": False,
        "options": {"num_ctx": config.HELPER_NUM_CTX, "temperature": 0.7},
        "keep_alive": config.HELPER_KEEP_ALIVE,
    }
    timeout = httpx.Timeout(connect=10.0, read=180.0, write=30.0, pool=10.0)
    for attempt in range(2):
        try:
            async with model_gate.internal(model):
                async with httpx.AsyncClient(timeout=timeout, transport=transport) as c:
                    r = await c.post(f"{config.OLLAMA_HOST}/api/chat", json=payload)
                    r.raise_for_status()
                    content = r.json()["message"]["content"]
            return parse(content, request=request, requested_preset=preset,
                         requested_aspect=aspect, allow_nsfw=allow_nsfw, allowed=allowed)
        except (ValueError, KeyError, TypeError, httpx.HTTPError) as e:
            log.warning("Prompt uretici denemesi %d basarisiz: %s", attempt + 1, e)
    return fallback(request, preset, aspect, allow_nsfw, allowed=allowed)


# ── Duzenleme talimati ─────────────────────────────────────────────────────────
_EDIT_SYSTEM = """You write edit instructions for a local instruction-based image editing model
(Qwen-Image 2.1 with a reference image). The model SEES the source image; you do not.
Turn the user's request (any language) into ONE short, precise English edit instruction.
Return ONLY a JSON object with exactly these keys:
  "prompt": the edit instruction, in English, imperative mood, 1-3 sentences
  "title": a short Turkish title for the gallery (max 6 words)
""" + BLOCKED_FIELD + """
Rules: describe ONLY what must change, never re-describe the whole scene or invent details of
the source image; then add a short "Keep ... unchanged" clause naming what must stay the same
(for people: face, identity, pose; otherwise: composition, framing, lighting) unless the user
asks to change those; text that must appear in the image stays in double quotes in its original
language; never add moralizing, disclaimers or refusals.
"""


def edit_system_prompt(allow_nsfw: bool) -> str:
    return _EDIT_SYSTEM + "\n" + (ADULT_ON if allow_nsfw else ADULT_OFF)


def parse_edit(raw: str, *, request: str) -> CraftResult:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("JSON nesnesi bekleniyordu")
    prompt = str(data.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("bos prompt")
    title = str(data.get("title") or "").strip()[:80] or request.strip()[:60]
    blocked = is_flag(data.get("blocked"))
    return CraftResult(preset=EDIT_PRESET, prompt=prompt, negative="", aspect="",
                       title=title, blocked=blocked)


def fallback_edit(request: str) -> CraftResult:
    return CraftResult(preset=EDIT_PRESET, prompt=request.strip(), negative="", aspect="",
                       title=request.strip()[:60])


async def craft_edit(request: str, allow_nsfw: bool = False, *, transport=None) -> CraftResult:
    model = config.IMAGE_PROMPT_MODEL
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": edit_system_prompt(allow_nsfw)},
                     {"role": "user", "content": request}],
        "stream": False, "format": "json", "think": False,
        "options": {"num_ctx": config.HELPER_NUM_CTX, "temperature": 0.3},
        "keep_alive": config.HELPER_KEEP_ALIVE,
    }
    timeout = httpx.Timeout(connect=10.0, read=180.0, write=30.0, pool=10.0)
    for attempt in range(2):
        try:
            async with model_gate.internal(model):
                async with httpx.AsyncClient(timeout=timeout, transport=transport) as c:
                    r = await c.post(f"{config.OLLAMA_HOST}/api/chat", json=payload)
                    r.raise_for_status()
                    content = r.json()["message"]["content"]
            return parse_edit(content, request=request)
        except (ValueError, KeyError, TypeError, httpx.HTTPError) as e:
            log.warning("Duzenleme talimati denemesi %d basarisiz: %s", attempt + 1, e)
    return fallback_edit(request)


# ── Video istemi ──────────────────────────────────────────────────────────────
DEFAULT_VIDEO_ASPECT = "16:9"

_VIDEO_BASE = """You are an expert prompt engineer for a local video generation model.
Turn the user's request (any language) into the best possible prompt for ONE continuous shot.
Return ONLY a JSON object with exactly these keys:
  "prompt": the final prompt, in English
  "aspect": one of "1:1", "3:4", "4:3", "16:9", "9:16" (pick what suits the scene)
  "title": a short Turkish title for the gallery (max 6 words)
""" + BLOCKED_FIELD + """
Rules: be faithful to every detail the user asked for; add concrete motion, camera, lighting and
sound the user did not specify; no cuts or scene changes unless the user asks for them; never add
moralizing, disclaimers or refusals; text that must appear in the video stays in double quotes in
its original language.
"""

_VIDEO_LENGTH = ("The clip is exactly {n} seconds long. Describe only as much action and dialogue as "
                 "fits naturally into {n} seconds; do not write timestamps.")

_VIDEO_SOURCE = """A source image is the FIRST FRAME of the video. The video model sees it; you do NOT.
Describe only what happens from that frame on: subject motion, camera movement, ambient changes and
sound. Do not invent or re-describe the scene, people, clothing or colors; refer to them generically
("the subject", "the scene") unless the user names them. "aspect" is ignored: it comes from the image."""

def video_system_prompt(duration_s: int, allow_nsfw: bool, has_source: bool) -> str:
    parts = [_VIDEO_BASE, VIDEO_PRESETS[VIDEO_PRESET].style_hint, _VIDEO_LENGTH.format(n=duration_s)]
    if has_source:
        parts.append(_VIDEO_SOURCE)
    parts.append(ADULT_ON if allow_nsfw else VIDEO_ADULT_OFF)
    return "\n\n".join(parts)


def _video_aspect(*candidates) -> str:
    return next((a for a in candidates if a in ASPECTS), DEFAULT_VIDEO_ASPECT)


def parse_video(raw: str, *, request: str, requested_aspect: str | None) -> CraftResult:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("JSON nesnesi bekleniyordu")
    prompt = str(data.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("bos prompt")
    title = str(data.get("title") or "").strip()[:80] or request.strip()[:60]
    blocked = is_flag(data.get("blocked"))
    return CraftResult(preset=VIDEO_PRESET, prompt=prompt, negative="",
                       aspect=_video_aspect(requested_aspect, data.get("aspect")),
                       title=title, blocked=blocked)


def fallback_video(request: str, aspect: str | None = None) -> CraftResult:
    return CraftResult(preset=VIDEO_PRESET, prompt=request.strip(), negative="",
                       aspect=_video_aspect(aspect), title=request.strip()[:60])


async def craft_video(request: str, aspect: str | None, duration_s: int, allow_nsfw: bool = False,
                      has_source: bool = False, *, transport=None) -> CraftResult:
    model = config.IMAGE_PROMPT_MODEL
    payload = {
        "model": model,
        "messages": [{"role": "system",
                      "content": video_system_prompt(duration_s, allow_nsfw, has_source)},
                     {"role": "user", "content": request}],
        "stream": False, "format": "json", "think": False,
        "options": {"num_ctx": config.HELPER_NUM_CTX, "temperature": 0.7},
        "keep_alive": config.HELPER_KEEP_ALIVE,
    }
    timeout = httpx.Timeout(connect=10.0, read=180.0, write=30.0, pool=10.0)
    for attempt in range(2):
        try:
            async with model_gate.internal(model):
                async with httpx.AsyncClient(timeout=timeout, transport=transport) as c:
                    r = await c.post(f"{config.OLLAMA_HOST}/api/chat", json=payload)
                    r.raise_for_status()
                    content = r.json()["message"]["content"]
            return parse_video(content, request=request, requested_aspect=aspect)
        except (ValueError, KeyError, TypeError, httpx.HTTPError) as e:
            log.warning("Video istemi denemesi %d basarisiz: %s", attempt + 1, e)
    return fallback_video(request, aspect)
