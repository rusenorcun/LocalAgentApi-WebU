"""Gorsel uretim yetkileri: kim uretebilir, hangi modeli kullanabilir, kim yetiskin icerik isteyebilir.

Uretim tum rollere aciktir; admin tek tek kullanicilari kapatabilir (can_generate_images = False).
Yetiskin icerik yalniz admin rolundedir, kisiye ozel izni yoktur."""
from typing import Iterable

from .. import config
from ..services.image_presets import PRESETS, SENSITIVE_PRESETS
from ..services.video_presets import VIDEO_PRESET


def can_generate(user) -> bool:
    if user is None:
        return False
    # None = satir henuz yazilmamis (kolon varsayilani: acik)
    return getattr(user, "role", None) == "admin" or getattr(user, "can_generate_images", None) in (None, True, 1)


def can_nsfw(user) -> bool:
    return getattr(user, "role", None) == "admin"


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


def video_granted(user) -> bool:
    """Izin listesi video modelini iceriyor mu? (NULL = varsayilan = evet; uretim yetkisine bakmaz)"""
    if getattr(user, "role", None) == "admin":
        return True
    raw = getattr(user, "allowed_image_presets", None)
    return raw is None or VIDEO_PRESET in {x.strip() for x in raw.split(",")}


def can_use_video(user) -> bool:
    """Video uretebilir mi? allowed_presets() yalniz gorsel presetlerini dondurur; video buradan sorulur."""
    return can_generate(user) and video_granted(user)


def features(user) -> list[str]:
    """Arayuzun gosterecegi ozellikler (menu, sayfa, dugme). Istemci rol/bayrak yorumlamaz.

    Yalniz gorunurluk icindir; her uc nokta yetkiyi ayrica kendisi denetler.
    """
    out = {
        "admin": getattr(user, "role", None) == "admin",
        "images": config.IMAGE_GEN_ENABLED and can_generate(user),
        "nsfw": can_nsfw(user),
    }
    return [k for k, on in out.items() if on]


def serialize_presets(keys: Iterable[str]) -> str:
    return ",".join(dict.fromkeys(k.strip() for k in keys if k and k.strip()))
