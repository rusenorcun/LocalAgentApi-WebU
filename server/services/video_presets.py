"""Video uretim preseti (LTX-2.5, ComfyUI). Gorsel PRESETS'ten AYRI tutulur: 'auto' gorsel
secimi ve gorsel istem yazari video modelini asla secmemelidir.

Dosya adlari scripts/comfy_models.json'daki "dest" adlariyla birebir aynidir.
"""
from dataclasses import dataclass

VIDEO_PRESET = "ltx25"
VIDEO_QUALITIES = ("fast", "quality")
VIDEO_DURATIONS = (3, 5, 10)        # saniye
DEFAULT_DURATION = 5
VIDEO_FPS = 24
MAX_VIDEO_SOURCES = 1               # gorselden video: ilk kare

# Model iki asamalidir (yari cozunurluk -> 2x latent buyutme): kenarlar 64'un kati olmali.
_MEGAPIXELS = {"fast": 0.4, "quality": 0.9}
_SIZES = {
    "fast": {"1:1": (640, 640), "3:4": (576, 768), "4:3": (768, 576),
             "16:9": (832, 448), "9:16": (448, 832)},
    "quality": {"1:1": (960, 960), "3:4": (832, 1088), "4:3": (1088, 832),
                "16:9": (1280, 704), "9:16": (704, 1280)},
}


@dataclass(frozen=True)
class VideoPreset:
    key: str
    label: str
    description: str
    unet: str
    text_encoder: str
    video_vae: str
    audio_vae: str
    upscaler: str
    style_hint: str
    timeout_s: int


VIDEO_PRESETS: dict[str, VideoPreset] = {
    VIDEO_PRESET: VideoPreset(
        key=VIDEO_PRESET, label="LTX-2.5 (video)",
        description="LTX-2.5 22B distilled · sesli video, metinden ya da görselden",
        unet="ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors",
        text_encoder="gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors",
        video_vae="ltx-2.5-video-vae-bf16.safetensors",
        audio_vae="ltx-2.5-audio-vae-bf16.safetensors",
        upscaler="ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors",
        style_hint=(
            "LTX-2.5 generates video WITH sound. Write one flowing English paragraph in present "
            "tense, in chronological order: shot type and subject, then the action beat by beat, "
            "camera movement, lighting and mood, and finally the audio (ambience, effects, music). "
            "Spoken lines go inside double quotes in their original language, naming who speaks and how."
        ),
        timeout_s=1800,
    ),
}


def video_size(quality: str, aspect: str) -> tuple[int, int]:
    return _SIZES[quality][aspect]


def video_size_for_source(src_w: int, src_h: int, quality: str) -> tuple[int, int]:
    """Kaynak gorselin en-boy oranina en yakin, 64'un kati cozunurluk (oran 1:2.4 ile sinirli)."""
    if src_w <= 0 or src_h <= 0:
        raise ValueError("gecersiz kaynak boyutu")
    ratio = min(2.4, max(1 / 2.4, src_w / src_h))
    h = (_MEGAPIXELS[quality] * 1_000_000 / ratio) ** 0.5
    return max(64, round(h * ratio / 64) * 64), max(64, round(h / 64) * 64)


def frame_count(duration_s: int) -> int:
    """LTX kare sayisi 8n+1 olmali; 24 fps'te her tam saniye bunu saglar."""
    return duration_s * VIDEO_FPS + 1
