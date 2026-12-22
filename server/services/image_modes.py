"""Uretim kipleri: gorsel uretme, duzenleme, video. Kipe ozel HER kural burada tanimlidir.

API (/api/v2/images/presets -> "modes", POST /jobs) ve Studyo formu bu tablodan beslenir.
YENI KIP / KALITE / SURE EKLEMEK: MODES'a satir ekle ya da var olani degistir; arayuz formu
kendini buna gore cizer.
"""
from dataclasses import dataclass

from ..safety.permissions import allowed_presets, can_use_preset, can_use_video
from .image_presets import (ASPECTS, EDIT_PRESET, MAX_EDIT_SOURCES, PRESETS, QUALITIES,
                            SENSITIVE_PRESETS, Preset)
from .video_presets import (DEFAULT_DURATION, MAX_VIDEO_SOURCES, VIDEO_DURATIONS, VIDEO_PRESET,
                            VIDEO_PRESETS, VIDEO_QUALITIES, frame_count, video_size)
from .workflow_builder import build, build_edit, build_video, validate

OFFLINE = "ComfyUI çevrimdışı"
BROKEN = "Doğrulama hatası"


@dataclass(frozen=True)
class Mode:
    key: str
    label: str
    qualities: tuple[str, ...]
    aspects: tuple[str, ...] = ()      # bos: en-boy orani kaynaktan gelir
    durations: tuple[int, ...] = ()    # saniye; bos: sure yok
    max_sources: int = 0
    source_required: bool = False
    pick_preset: bool = False          # kullanici model/negatif/LoRA secebilir
    preset: str | None = None          # kipin sabit modeli
    denied: str = "Bu model için izniniz yok"
    source_audit: str | None = None    # kaynak kullanilinca yazilan denetim kaydi


MODES: dict[str, Mode] = {m.key: m for m in (
    Mode("generate", "Görsel", QUALITIES, aspects=ASPECTS, pick_preset=True),
    Mode("edit", "Düzenle", QUALITIES, max_sources=MAX_EDIT_SOURCES, source_required=True,
         preset=EDIT_PRESET, denied="Düzenleme modeli için izniniz yok", source_audit="image_edit"),
    Mode("video", "Video", VIDEO_QUALITIES, aspects=ASPECTS, durations=VIDEO_DURATIONS,
         max_sources=MAX_VIDEO_SOURCES, preset=VIDEO_PRESET,
         denied="Video modeli için izniniz yok", source_audit="video_from_image"),
)}


class ModeError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def permitted(mode: Mode, user, preset: str = "auto") -> bool:
    if mode.key == "video":
        return can_use_video(user)
    return can_use_preset(user, mode.preset or preset)


def check(mode: Mode, user, *, quality: str, source_count: int, preset: str = "auto") -> None:
    """Istek bu kipte gecerli mi? Degilse ModeError (HTTP kodu + kullaniciya gosterilecek metin)."""
    if quality not in mode.qualities:
        raise ModeError(422, f"{mode.label} için bu kalite desteklenmiyor")
    if mode.source_required and not source_count:
        raise ModeError(422, "Düzenleme için kaynak görsel gerekli")
    if mode.max_sources and source_count > mode.max_sources:
        raise ModeError(422, f"{mode.label} için en fazla {mode.max_sources} kaynak görsel kullanılabilir")
    if not permitted(mode, user, preset):
        raise ModeError(403, mode.denied)


# ── Kurulu ComfyUI ile neler calisir ─────────────────────────────────────────

def _problems(info: dict | None, make) -> list[str]:
    """Grafik kurulu ComfyUI'da calisir mi? Bos liste = evet."""
    if not info:
        return [OFFLINE]
    try:
        return validate(make(), info)
    except Exception:  # noqa: BLE001  bozuk object_info -> 500 yerine "yok" say
        return [BROKEN]


def _video_problems(info: dict | None, source: str | None = None) -> list[str]:
    # Dosyalar kaliteden bagimsizdir: tek kontrol yeter.
    w, h = video_size("fast", "16:9")
    return _problems(info, lambda: build_video(
        VIDEO_PRESETS[VIDEO_PRESET], "x", "", w, h, frame_count(DEFAULT_DURATION), 0, source))


def _describe_preset(p: Preset, info: dict | None) -> dict:
    available, missing = [], []
    w, h = p.resolutions["1:1"]
    for q in QUALITIES:
        problems = _problems(info, lambda q=q: build(p, q, "x", "", w, h, 0, []))
        if problems:
            missing.extend(x for x in problems if x not in missing)
        else:
            available.append(q)
    supports_edit = bool(p.supports_edit and available) and not _problems(
        info, lambda: build_edit(p, "x", ["x.png"], 512, 512, 0, []))
    return {"key": p.key, "label": p.label, "description": p.description,
            "aspects": list(p.resolutions), "supports_negative": p.supports_negative,
            "available_qualities": available, "missing": missing,
            "sensitive": p.key in SENSITIVE_PRESETS, "supports_edit": supports_edit}


def _describe_mode(mode: Mode, presets: list[dict], info: dict | None) -> dict:
    qualities, max_sources = list(mode.qualities), mode.max_sources
    if mode.key == "video":
        missing = _video_problems(info)
        if missing or _video_problems(info, "x.png"):
            max_sources = 0            # gorselden video dugumleri yok: yalniz metinden
    else:
        usable = [p for p in presets if mode.pick_preset or (p["key"] == mode.preset and p["supports_edit"])]
        qualities = [q for q in mode.qualities if any(q in p["available_qualities"] for p in usable)]
        missing = [] if qualities else list(dict.fromkeys(
            x for p in presets if mode.pick_preset or p["key"] == mode.preset for x in p["missing"]))
    available = bool(qualities) and not missing
    return {"key": mode.key, "label": mode.label, "available": available, "missing": missing,
            "qualities": qualities if available else [], "aspects": list(mode.aspects),
            "durations": list(mode.durations), "max_sources": max_sources,
            "source_required": mode.source_required, "pick_preset": mode.pick_preset}


def describe(user, info: dict | None) -> tuple[list[dict], list[dict]]:
    """(presets, modes): kullanicinin izinli oldugu modeller ve kipler, kurulum durumuyla."""
    allowed = set(allowed_presets(user))
    presets = [_describe_preset(p, info) for p in PRESETS.values() if p.key in allowed]
    modes = [_describe_mode(m, presets, info) for m in MODES.values() if permitted(m, user)]
    return presets, modes
