"""ComfyUI API-format workflow kurucu (saf fonksiyonlar, I/O yok).

Asamalar: base -> (quality/max) 1.5x piksel buyutme + dusuk denoise ikinci
gecis + FaceDetailer -> (max) 4x model buyutme + 0.5x. Node/giris adlari kurulu
ComfyUI'in /object_info ciktisina karsi validate() ile dogrulanir.
"""
from .image_presets import EDIT_REF_RESOLUTION, LoraRef, Preset
from .video_presets import VIDEO_FPS, VideoPreset

REFINE_SCALE = 1.5
REFINE_DENOISE = 0.32
FACE_DENOISE = 0.35
FACE_DETECTOR = "bbox/face_yolov8m.pt"
UPSCALE_MODEL = "4x-UltraSharp.pth"
SAVE_PREFIX = "localagent/img"
VIDEO_PREFIX = "localagent/vid"
POSTER_PREFIX = "localagent/vid_poster"

# Impact Pack FaceDetailer zorunlu girisleri (surume gore degisebilir;
# Gorev 14'te /object_info ile dogrulanir).
FACE_DETAILER_DEFAULTS = {
    "guide_size": 512, "guide_size_for": True, "max_size": 1024,
    "feather": 5, "noise_mask": True, "force_inpaint": True,
    "bbox_threshold": 0.5, "bbox_dilation": 10, "bbox_crop_factor": 3.0,
    "sam_detection_hint": "center-1", "sam_dilation": 0, "sam_threshold": 0.93,
    "sam_bbox_expansion": 0, "sam_mask_hint_threshold": 0.7,
    "sam_mask_hint_use_negative": "False", "drop_size": 10, "wildcard": "", "cycle": 1,
}


class _Graph:
    def __init__(self):
        self.nodes: dict[str, dict] = {}

    def add(self, class_type: str, **inputs) -> str:
        nid = str(len(self.nodes) + 1)
        self.nodes[nid] = {"class_type": class_type, "inputs": inputs}
        return nid


def _out(nid: str, idx: int = 0) -> list:
    return [nid, idx]


def build(preset: Preset, quality: str, prompt: str, negative: str,
          width: int, height: int, seed: int, loras: list[LoraRef]) -> dict:
    if quality not in ("fast", "quality", "max"):
        raise ValueError(f"gecersiz kalite: {quality}")
    g = _Graph()
    if preset.family == "qwen21":
        return _build_qwen21(g, preset, prompt, negative, width, height, seed, loras)
    is_checkpoint = preset.unet_loader == "checkpoint"
    if is_checkpoint:
        ckpt = g.add("CheckpointLoaderSimple", ckpt_name=preset.unet)
        model, clip, vae = _out(ckpt, 0), _out(ckpt, 1), _out(ckpt, 2)
    else:
        if preset.unet_loader == "gguf":
            model = _out(g.add("UnetLoaderGGUF", unet_name=preset.unet))
        else:
            model = _out(g.add("UNETLoader", unet_name=preset.unet, weight_dtype=preset.weight_dtype))
        clip = _out(g.add("CLIPLoader", clip_name=preset.text_encoder, type=preset.clip_type))
        vae = _out(g.add("VAELoader", vae_name=preset.vae))
    for lora in (*preset.default_loras, *loras):
        model = _out(g.add("LoraLoaderModelOnly", model=model, lora_name=lora.name,
                           strength_model=lora.strength))
    if preset.shift is not None:
        model = _out(g.add("ModelSamplingAuraFlow", model=model, shift=preset.shift))

    pos = _out(g.add("CLIPTextEncode", clip=clip, text=prompt))
    if preset.supports_negative:
        neg = _out(g.add("CLIPTextEncode", clip=clip, text=negative or ""))
    else:
        neg = _out(g.add("ConditioningZeroOut", conditioning=pos))

    def sampler(latent, steps, denoise, s):
        return _out(g.add(
            "KSampler", model=model, seed=s, steps=steps, cfg=preset.cfg,
            sampler_name=preset.sampler, scheduler=preset.scheduler,
            positive=pos, negative=neg, latent_image=latent, denoise=denoise,
        ))

    # SDXL checkpoint'leri 4 kanalli latent kullanir; digerleri 16 kanalli (SD3 bicimi).
    latent = _out(g.add("EmptyLatentImage" if is_checkpoint else "EmptySD3LatentImage",
                        width=width, height=height, batch_size=1))
    image = _out(g.add("VAEDecode", samples=sampler(latent, preset.steps, 1.0, seed), vae=vae))

    if quality in ("quality", "max"):
        big = _out(g.add("ImageScaleBy", image=image, upscale_method="lanczos",
                         scale_by=REFINE_SCALE))
        lat2 = _out(g.add("VAEEncode", pixels=big, vae=vae))
        image = _out(g.add("VAEDecode",
                           samples=sampler(lat2, preset.refine_steps, REFINE_DENOISE, seed + 1),
                           vae=vae))
        det = _out(g.add("UltralyticsDetectorProvider", model_name=FACE_DETECTOR))
        image = _out(g.add(
            "FaceDetailer", image=image, model=model, clip=clip, vae=vae,
            positive=pos, negative=neg, bbox_detector=det, seed=seed,
            steps=preset.refine_steps, cfg=preset.cfg, sampler_name=preset.sampler,
            scheduler=preset.scheduler, denoise=FACE_DENOISE, **FACE_DETAILER_DEFAULTS,
        ))

    if quality == "max":
        um = _out(g.add("UpscaleModelLoader", model_name=UPSCALE_MODEL))
        up = _out(g.add("ImageUpscaleWithModel", upscale_model=um, image=image))
        image = _out(g.add("ImageScaleBy", image=up, upscale_method="lanczos", scale_by=0.5))

    g.add("SaveImage", images=image, filename_prefix=SAVE_PREFIX)
    return g.nodes


def _build_qwen21(g: _Graph, preset: Preset, prompt: str, negative: str, width: int, height: int,
                  seed: int, loras: list[LoraRef]) -> dict:
    """Qwen-Image 2.1 (resmi ComfyUI sablonu): TextEncodeQwenImage21 + QwenImage21Cache,
    yerel EmptyLatentImage, refine/yuz/buyutme YOK (kalite cozunurlukle artar,
    boyut cagiran tarafindan target_size() ile verilir)."""
    model = _out(g.add("UNETLoader", unet_name=preset.unet, weight_dtype=preset.weight_dtype))
    clip = _out(g.add("CLIPLoader", clip_name=preset.text_encoder, type=preset.clip_type))
    vae = _out(g.add("VAELoader", vae_name=preset.vae))
    for lora in (*preset.default_loras, *loras):
        model = _out(g.add("LoraLoaderModelOnly", model=model, lora_name=lora.name,
                           strength_model=lora.strength))
    model = _out(g.add("QwenImage21Cache", model=model, device="auto", dtype="default"))
    enc = g.add("TextEncodeQwenImage21", clip=clip, prompt=prompt, negative_prompt=negative or "",
                resolution=1024)
    latent = _out(g.add("EmptyLatentImage", width=width, height=height, batch_size=1))
    samples = _out(g.add(
        "KSampler", model=model, seed=seed, steps=preset.steps, cfg=preset.cfg,
        sampler_name=preset.sampler, scheduler=preset.scheduler,
        positive=_out(enc, 0), negative=_out(enc, 1), latent_image=latent, denoise=1.0,
    ))
    image = _out(g.add("VAEDecode", samples=samples, vae=vae))
    g.add("SaveImage", images=image, filename_prefix=SAVE_PREFIX)
    return g.nodes


def build_edit(preset: Preset, prompt: str, sources: list[str], width: int, height: int,
               seed: int, loras: list[LoraRef] = ()) -> dict:
    """Referans gorselli (talimatli) duzenleme. sources: ComfyUI input'undaki LoadImage adlari.

    Qwen-Image 2.1: kaynaklar TextEncodeQwenImage21'in 'images' AUTOGROW girisine
    (API bicimi 'images.image_N') ve VAE ile latent olarak verilir; cikti bos latentten uretilir.
    """
    if not preset.supports_edit or preset.family != "qwen21":
        raise ValueError(f"{preset.key} duzenlemeyi desteklemiyor")
    if not sources:
        raise ValueError("en az bir kaynak gorsel gerekli")
    g = _Graph()
    model = _out(g.add("UNETLoader", unet_name=preset.unet, weight_dtype=preset.weight_dtype))
    clip = _out(g.add("CLIPLoader", clip_name=preset.text_encoder, type=preset.clip_type))
    vae = _out(g.add("VAELoader", vae_name=preset.vae))
    for lora in (*preset.default_loras, *loras):
        model = _out(g.add("LoraLoaderModelOnly", model=model, lora_name=lora.name,
                           strength_model=lora.strength))
    model = _out(g.add("QwenImage21Cache", model=model, device="auto", dtype="default"))
    refs = {f"images.image_{i + 1}": _out(g.add("LoadImage", image=name))
            for i, name in enumerate(sources)}
    enc = g.add("TextEncodeQwenImage21", clip=clip, prompt=prompt, negative_prompt="",
                resolution=EDIT_REF_RESOLUTION, vae=vae, **refs)
    latent = _out(g.add("EmptyLatentImage", width=width, height=height, batch_size=1))
    samples = _out(g.add(
        "KSampler", model=model, seed=seed, steps=preset.steps, cfg=preset.cfg,
        sampler_name=preset.sampler, scheduler=preset.scheduler,
        positive=_out(enc, 0), negative=_out(enc, 1), latent_image=latent, denoise=1.0,
    ))
    image = _out(g.add("VAEDecode", samples=samples, vae=vae))
    g.add("SaveImage", images=image, filename_prefix=SAVE_PREFIX)
    return g.nodes


# LTX-2.5 distilled sigma cizelgeleri ve ilk kare gucleri (resmi ComfyUI t2v/i2v sablonlari).
_LTX_SIGMAS = "1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0"
_LTX_REFINE_SIGMAS = "0.85, 0.7250, 0.4219, 0.0"
_LTX_NEGATIVE = "pc game, console game, video game, cartoon, childish, ugly"


def build_video(preset: VideoPreset, prompt: str, negative: str, width: int, height: int,
                frames: int, seed: int, source: str | None = None) -> dict:
    """LTX-2.5 sesli video: yari cozunurlukte uretim -> 2x latent buyutme -> ikinci gecis.

    source: ComfyUI input'undaki LoadImage adi (ilk kare); None = metinden video.
    Ciktilar: MP4 (SaveVideo) + kapak karesi PNG (SaveImage).
    """
    if width % 64 or height % 64:
        raise ValueError("video kenarlari 64'un kati olmali")
    g = _Graph()
    model = _out(g.add("UNETLoader", unet_name=preset.unet, weight_dtype="default"))
    clip = _out(g.add("CLIPLoader", clip_name=preset.text_encoder, type="ltxv", device="default"))
    vae = _out(g.add("VAELoader", vae_name=preset.video_vae))
    audio_vae = _out(g.add("VAELoader", vae_name=preset.audio_vae))
    cond = g.add("LTXVConditioning", frame_rate=float(VIDEO_FPS),
                 positive=_out(g.add("CLIPTextEncode", clip=clip, text=prompt)),
                 negative=_out(g.add("CLIPTextEncode", clip=clip, text=negative or _LTX_NEGATIVE)))
    image = None
    if source:
        image = _out(g.add("LTXVPreprocess", image=_out(g.add("LoadImage", image=source)),
                           img_compression=18))

    def first_frame(latent, strength):
        if image is None:
            return latent
        return _out(g.add("LTXVImgToVideoInplace", vae=vae, image=image, latent=latent,
                          strength=strength, bypass=False))

    def sample(video, audio, sigmas, s):
        guider = _out(g.add("LTXVDualCFGGuider", model=model, positive=_out(cond, 0),
                            negative=_out(cond, 1), video_cfg=1.0, audio_cfg=1.0))
        av = _out(g.add("LTXVConcatAVLatent", video_latent=video, audio_latent=audio))
        out = _out(g.add(
            "SamplerCustomAdvanced", noise=_out(g.add("RandomNoise", noise_seed=s)), guider=guider,
            sampler=_out(g.add("KSamplerSelect", sampler_name="euler_ancestral")),
            sigmas=_out(g.add("ManualSigmas", sigmas=sigmas)), latent_image=av))
        return g.add("LTXVSeparateAVLatent", av_latent=out)

    video = _out(g.add("EmptyLTXVLatentVideo", width=width // 2, height=height // 2,
                       length=frames, batch_size=1))
    audio = _out(g.add("LTXVEmptyLatentAudio", frames_number=frames, frame_rate=VIDEO_FPS,
                       batch_size=1, audio_vae=audio_vae))
    low = sample(first_frame(video, 0.7), audio, _LTX_SIGMAS, seed)
    upscaler = _out(g.add("LatentUpscaleModelLoader", model_name=preset.upscaler))
    big = _out(g.add("LTXVLatentUpsampler", samples=_out(low, 0), upscale_model=upscaler, vae=vae))
    high = sample(first_frame(big, 1.0), _out(low, 1), _LTX_REFINE_SIGMAS, seed + 1)

    images = _out(g.add("VAEDecodeTiled", samples=_out(high, 0), vae=vae, tile_size=512, overlap=64,
                        temporal_size=64, temporal_overlap=16))
    sound = _out(g.add("LTXVAudioVAEDecode", samples=_out(high, 1), audio_vae=audio_vae))
    movie = _out(g.add("CreateVideo", images=images, fps=float(VIDEO_FPS), audio=sound))
    # H.264 acikca secilir: tarayicida <video> ile oynatilabilsin.
    g.add("SaveVideo", video=movie, filename_prefix=VIDEO_PREFIX,
          **{"format": "mp4", "format.codec": "h264"})
    poster = _out(g.add("ImageFromBatch", image=images, batch_index=0, length=1))
    g.add("SaveImage", images=poster, filename_prefix=POSTER_PREFIX)
    return g.nodes


def _is_link(value) -> bool:
    return isinstance(value, list) and len(value) == 2 and isinstance(value[0], str)


def _options(spec) -> list | None:
    """object_info giris tanimindan combo seceneklerini cikarir (eski ve yeni bicim)."""
    if not isinstance(spec, (list, tuple)) or not spec:
        return None
    head = spec[0]
    if isinstance(head, list):
        return head
    if head == "COMBO" and len(spec) > 1 and isinstance(spec[1], dict):
        return spec[1].get("options")
    return None


def _optional_autogrow(spec) -> bool:
    """object_info'da 'required' gorunen ama min=0 olan COMFY_AUTOGROW giris (orn. referans gorseller)."""
    if not isinstance(spec, (list, tuple)) or len(spec) < 2 or not isinstance(spec[1], dict):
        return False
    template = spec[1].get("template")
    return str(spec[0]).startswith("COMFY_AUTOGROW") and isinstance(template, dict) and template.get("min", 1) == 0


def validate(workflow: dict, object_info: dict) -> list[str]:
    problems: list[str] = []
    for node in workflow.values():
        ct = node["class_type"]
        info = object_info.get(ct)
        if info is None:
            problems.append(f"Eksik node: {ct}")
            continue
        sections = info.get("input", {})
        required = sections.get("required", {})
        inputs = node["inputs"]
        for name, spec in required.items():
            if name not in inputs and not _optional_autogrow(spec):
                problems.append(f"{ct}: zorunlu giris eksik: {name}")
        specs = {**sections.get("optional", {}), **required}
        for name, value in inputs.items():
            if _is_link(value):
                continue
            if ct == "LoadImage" and name == "image":
                continue  # kaynak, is sirasinda /upload/image ile yuklenir
            opts = _options(specs.get(name))
            if opts is not None and isinstance(value, str) and value not in opts:
                problems.append(f"{ct}.{name}: '{value}' bulunamadi")
    return list(dict.fromkeys(problems))
