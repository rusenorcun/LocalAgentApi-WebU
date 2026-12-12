"""Gorsel uretim yetkileri. Admin her zaman yetkilidir."""
from typing import Iterable

from .image_presets import PRESETS, SENSITIVE_PRESETS


def can_generate(user) -> bool:
    return getattr(user, "role", None) == "admin" or bool(getattr(user, "can_generate_images", False))


def can_nsfw(user) -> bool:
    return getattr(user, "role", None) == "admin" or bool(getattr(user, "can_nsfw_images", False))


def allowed_presets(user) -> tuple[str, ...]:
    """Kullanicinin kullanabilecegi preset anahtarlari (PRESETS sirasinda).

    Tek dogruluk kaynagi: Stüdyo, API, sohbet araci, prompt yazari ve worker bunu cagirir.
    NULL = varsayilan (hassaslar haric), '' = hicbiri, 'a,b' = tam liste; bilinmeyenler yok sayilir.
    """
    if getattr(user, "role", None) == "admin":
        return tuple(PRESETS)
    raw = getattr(user, "allowed_image_presets", None)
    if raw is None:
        return tuple(k for k in PRESETS if k not in SENSITIVE_PRESETS)
    chosen = {x.strip() for x in raw.split(",") if x.strip()}
    return tuple(k for k in PRESETS if k in chosen)


def can_use_preset(user, preset: str) -> bool:
    allowed = allowed_presets(user)
    if preset == "auto":
        return bool(allowed)
    return preset in allowed


def serialize_presets(keys: Iterable[str]) -> str:
    return ",".join(dict.fromkeys(k.strip() for k in keys if k and k.strip()))
