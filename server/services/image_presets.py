"""Gorsel uretim presetleri (ComfyUI model dosyalari + ornekleme ayarlari).

Dosya adlari, scripts/comfy_models.json'daki "dest" adlariyla BIREBIR aynidir
(indirme betigi dosyalari bu yerel adlarla kaydeder). Sayilar baslangic
degerleridir; scripts/image_smoke.py olcumleriyle kalibre edilir.
"""
from dataclasses import dataclass

ASPECTS = ("1:1", "3:4", "4:3", "16:9", "9:16")
QUALITIES = ("fast", "quality", "max")

_RES_1024 = {
    "1:1": (1024, 1024), "3:4": (896, 1152), "4:3": (1152, 896),
    "16:9": (1344, 768), "9:16": (768, 1344),
}
_RES_QWEN = {
    "1:1": (1328, 1328), "3:4": (1140, 1472), "4:3": (1472, 1140),
    "16:9": (1664, 928), "9:16": (928, 1664),
}


@dataclass(frozen=True)
class LoraRef:
    name: str
    strength: float = 1.0


@dataclass(frozen=True)
class Preset:
    key: str
    label: str
    description: str
    unet: str
    unet_loader: str          # "unet" (UNETLoader) | "gguf" (UnetLoaderGGUF) | "checkpoint" (CheckpointLoaderSimple:
                              # unet = checkpoint dosyasi, text_encoder/clip_type/vae bos; CLIP ve VAE dosyanin icinde)
    weight_dtype: str         # UNETLoader icin; gguf'ta kullanilmaz
    text_encoder: str
    clip_type: str            # CLIPLoader "type" degeri (object_info ile dogrula)
    vae: str
    steps: int
    cfg: float
    sampler: str
    scheduler: str
    refine_steps: int
    supports_negative: bool
    shift: float | None       # ModelSamplingAuraFlow shift (None = dugum yok)
    resolutions: dict
    style_hint: str           # prompt ureticisine presete ozel uslup notu
    timeout_s: int            # modelin diskten soguk yuklenmesi DAHIL (100+ sn surebilir)
    default_loras: tuple = ()
    family: str = "default"   # "qwen21": Qwen-Image 2.1 ozel dugumleri, kalite = cozunurluk kademesi
    supports_edit: bool = False  # referans gorselle (talimatli) duzenleme

    @property
    def files(self) -> tuple[str, ...]:
        """Gereken model dosyalari: ComfyUI models/ altinda 'klasor/ad' (manifest "dest" adlari)."""
        if self.unet_loader == "checkpoint":
            base = (f"checkpoints/{self.unet}",)
        else:
            base = (f"diffusion_models/{self.unet}", f"text_encoders/{self.text_encoder}", f"vae/{self.vae}")
        return (*base, *(f"loras/{x.name}" for x in self.default_loras))


# Qwen-Image 2.1 dogal 2K uretir: refine/yuz/buyutme asamalari yerine kalite
# cozunurlukle artar (taban 1 MP -> 2.25 MP -> 4 MP).
_QWEN21_SCALE = {"fast": 1.0, "quality": 1.5, "max": 2.0}


# Duzenleme: cikti kaynagin en-boy oranini korur; kalite = megapiksel kademesi.
# Faz 0 olcumu (docs/superpowers/plans/2026-12-08-image-editing.md §1.1): kadraj her kademede korunur.
EDIT_MEGAPIXELS = {"fast": 1.0, "quality": 2.25, "max": 4.0}
EDIT_REF_RESOLUTION = 1024
MAX_EDIT_SOURCES = 3


def edit_target_size(src_w: int, src_h: int, quality: str) -> tuple[int, int]:
    """Kaynak en-boy oranini koruyarak kaliteye gore ~MP cozunurluk (32'nin kati)."""
    if src_w <= 0 or src_h <= 0:
        raise ValueError("gecersiz kaynak boyutu")
    ratio = src_w / src_h
    h = (EDIT_MEGAPIXELS[quality] * 1_000_000 / ratio) ** 0.5
    w = h * ratio
    return max(32, int(round(w / 32)) * 32), max(32, int(round(h / 32)) * 32)


def target_size(preset: Preset, quality: str, aspect: str) -> tuple[int, int]:
    """Preset + kalite + en-boy icin uretilecek cozunurluk (32'nin kati)."""
    w, h = preset.resolutions[aspect]
    if preset.family == "qwen21":
        f = _QWEN21_SCALE[quality]
        w, h = (int(round(w * f / 32)) * 32, int(round(h * f / 32)) * 32)
    return w, h


PRESETS: dict[str, Preset] = {
    "zimage": Preset(
        key="zimage", label="Z-Image (hızlı foto)",
        description="Z-Image-Turbo · 8 adım, yüksek fotogerçekçilik",
        unet="z_image_turbo_bf16.safetensors", unet_loader="unet", weight_dtype="default",
        text_encoder="qwen_3_4b.safetensors", clip_type="lumina2",
        vae="flux_ae.safetensors",
        steps=8, cfg=1.0, sampler="res_multistep", scheduler="simple", refine_steps=6,
        supports_negative=False, shift=3.0, resolutions=_RES_1024,
        style_hint=(
            "Z-Image Turbo: write one long, highly detailed natural-language paragraph "
            "(80-200 words) like a photographer's shot description: subject, expression, "
            "materials, environment, light direction and quality, camera, lens, film stock. "
            "Negative prompts are IGNORED; express everything positively. Return negative as ''."
        ),
        timeout_s=300,
    ),
    "qwen": Preset(
        key="qwen", label="Qwen-Image (yazı / kompozisyon)",
        description="Qwen-Image-2512 Q8 · Lightning 8 adım, en iyi yazı çizimi (CPU offload)",
        unet="qwen_image_2512_Q8_0.gguf", unet_loader="gguf", weight_dtype="default",
        text_encoder="qwen_2.5_vl_7b_fp8_scaled.safetensors", clip_type="qwen_image",
        vae="qwen_image_vae.safetensors",
        steps=8, cfg=1.0, sampler="euler", scheduler="simple", refine_steps=8,
        supports_negative=False, shift=3.0, resolutions=_RES_QWEN,
        style_hint=(
            "Qwen-Image: describe the layout explicitly (what is where: top/left/center), "
            "typography style, colors and every object. Any text that must appear in the image "
            "goes inside double quotes, exactly as it should be rendered, in its original "
            "language. Negative prompts are IGNORED; return negative as ''."
        ),
        timeout_s=420,
        default_loras=(LoraRef("qwen_image_lightning_8step.safetensors", 1.0),),
    ),
    "qwen21": Preset(
        key="qwen21", label="Qwen-Image 2.1 (en yüksek kalite)",
        description=("Qwen-Image 2.1 · 7B, 25 adım, doğal 2K, güçlü yazı çizimi. "
                     "Kalite kademeleri çözünürlüktür: Hızlı ~1 MP, Kaliteli ~2.25 MP, Maksimum ~4 MP"),
        unet="qwen_image_2.1_bf16.safetensors", unet_loader="unet", weight_dtype="default",
        text_encoder="qwen3vl_8b_int8_convrot.safetensors", clip_type="qwen_image",
        vae="qwen_image_2.1_vae_bf16.safetensors",
        steps=25, cfg=1.0, sampler="euler", scheduler="simple", refine_steps=0,
        supports_negative=False, shift=None, resolutions=_RES_1024,
        style_hint=(
            "Qwen-Image 2.1: write one long, concrete English paragraph describing the finished image "
            "as if looking at it: subject, layout (what is where), materials, lighting, camera/lens, "
            "style. Any text that must appear in the image goes inside double quotes, exactly as it "
            "should be rendered, in its original language. Negative prompts are IGNORED; "
            "return negative as ''."
        ),
        timeout_s=480, family="qwen21", supports_edit=True,
    ),
    "juggernaut": Preset(
        key="juggernaut", label="Juggernaut XL v9 (SDXL foto)",
        description="Juggernaut XL v9 · SDXL, 35 adım, sinematik fotogerçekçilik, negatif prompt destekli",
        unet="juggernaut_xl_v9.safetensors", unet_loader="checkpoint", weight_dtype="default",
        text_encoder="", clip_type="", vae="",
        # Model kartinin onerisi: DPM++ 2M Karras, 30-40 adim, CFG 3-7 (dusuk = daha gercekci)
        steps=35, cfg=5.0, sampler="dpmpp_2m", scheduler="karras", refine_steps=15,
        supports_negative=True, shift=None, resolutions=_RES_1024,
        style_hint=(
            "Juggernaut XL (SDXL): write a concise English prompt of at most 60 words as comma-separated "
            "descriptive phrases, most important first: subject, action, setting, lighting, camera/lens, "
            "photographic style. It cannot render long text. Negative prompts work but heavy ones hurt: "
            "return negative as '' unless the user names something to avoid, then list only those things."
        ),
        timeout_s=300,
    ),
}

DEFAULT_PRESET = "zimage"
EDIT_PRESET = "qwen21"

# Admin onayi gerektiren presetler: kullaniciya ozel izin verilmedikce kapali.
# Sansursuz modeller (Chroma, Heretic kodlayicili Qwen 2.1) kaldirildi; liste
# mekanizma olarak korunur, su an bos.
SENSITIVE_PRESETS: tuple[str, ...] = ()
