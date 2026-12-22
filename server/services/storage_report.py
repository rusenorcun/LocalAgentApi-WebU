"""Modeller > Disk sekmesi icin salt-okunur disk/model raporu (silme/indirme YOK)."""
import asyncio
import json
import logging
from pathlib import Path

import httpx

from .. import config
from .comfy_client import ComfyClient, ComfyError
from .image_presets import PRESETS
from .video_presets import VIDEO_PRESETS

log = logging.getLogger(__name__)

_GB = 1024 ** 3
_MANIFEST = config.BASE_DIR / "scripts" / "comfy_models.json"
# ComfyUI listesi -> dosyanin diskteki klasoru (.gguf modelleri ayri bir listede gelir).
_API_FOLDERS = {
    "diffusion_models": "diffusion_models", "unet_gguf": "diffusion_models", "text_encoders": "text_encoders",
    "vae": "vae", "loras": "loras", "latent_upscale_models": "latent_upscale_models",
    "upscale_models": "upscale_models", "ultralytics": "ultralytics",
}
# ComfyUI'nin kendi (model olmayan) dosyalari: "kullanilmiyor" diye gosterilip silinmeye itmesin.
_IGNORED_FOLDERS = {"configs", "vae_approx"}
_NON_MODEL_EXT = {".yaml", ".yml", ".json", ".txt", ".md", ".py", ".log"}


def _gb(n: int) -> float:
    return round(n / _GB, 2)


def expected_files() -> dict[str, list[str]]:
    """'klasor/ad' -> o dosyayi kullanan preset anahtarlari (gorsel/video preset alanlari + indirme manifesti)."""
    exp: dict[str, set[str]] = {}
    for p in PRESETS.values():
        exp.setdefault(f"diffusion_models/{p.unet}", set()).add(p.key)
        exp.setdefault(f"text_encoders/{p.text_encoder}", set()).add(p.key)
        exp.setdefault(f"vae/{p.vae}", set()).add(p.key)
        for lora in p.default_loras:
            exp.setdefault(f"loras/{lora.name}", set()).add(p.key)
    for v in VIDEO_PRESETS.values():
        for dest in (f"diffusion_models/{v.unet}", f"text_encoders/{v.text_encoder}", f"vae/{v.video_vae}",
                     f"vae/{v.audio_vae}", f"latent_upscale_models/{v.upscaler}"):
            exp.setdefault(dest, set()).add(v.key)
    try:
        for f in json.loads(_MANIFEST.read_text("utf-8"))["files"]:
            exp.setdefault(f["dest"], set()).update(f["presets"])
    except (OSError, ValueError, KeyError):
        log.warning("comfy_models.json okunamadi; yalniz preset alanlari kullaniliyor")
    return {k: sorted(v) for k, v in exp.items()}


def _scan_comfy(root: Path) -> list[dict]:
    out = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        parts = p.relative_to(root).parts
        if len(parts) < 2 or any(x.startswith(".") for x in parts) or parts[0] in _IGNORED_FOLDERS:
            continue
        if p.suffix.lower() in _NON_MODEL_EXT:
            continue
        if parts[-1].startswith("put_") and parts[-1].endswith("_here"):
            continue
        try:
            size = p.stat().st_size
        except OSError:          # tarama sirasinda silinen/erisilemeyen dosya raporu dusurmesin
            continue
        out.append({"folder": parts[0], "name": "/".join(parts[1:]), "size": size})
    return out


def _scan_images(root: Path) -> tuple[int, int]:
    count = size = 0
    if root.is_dir():
        for p in root.rglob("*"):
            try:
                if not p.is_file():
                    continue
                size += p.stat().st_size
            except OSError:
                continue
            count += p.suffix in (".png", ".mp4") and "uploads" not in p.parts  # duzenleme kaynaklari sayilmaz
    return int(count), size


def build_report(*, comfy_dir: Path | None, comfy_names: dict[str, list[str]] | None,
                 ollama_tags: list[dict], ollama_ps: list[dict], images_dir: Path,
                 ollama_online: bool = True) -> dict:
    exp = expected_files()
    if comfy_dir is not None:
        source = "mount"
        files = _scan_comfy(comfy_dir)
    elif comfy_names is not None:
        source = "api"
        files = [{"folder": folder, "name": n, "size": None}
                 for folder, names in comfy_names.items() for n in names]
    else:
        source, files = "none", []
    rows, seen = [], set()
    for f in files:
        key = f"{f['folder']}/{f['name']}"
        seen.add(key)
        rows.append({**f, "used_by": exp.get(key, []), "present": True})
    rows.sort(key=lambda r: (-(r["size"] or 0), r["folder"], r["name"]))   # en buyukler ustte
    # API kaynaginda yalniz listesi alinabilen klasorler yargilanir; bilinmeyen "eksik" sayilmaz.
    missing = ([{"name": k, "needed_by": v} for k, v in sorted(exp.items())
                if k not in seen and (source == "mount" or k.split("/")[0] in comfy_names)]
               if source != "none" else [])
    loaded = {m.get("name") or m.get("model") for m in ollama_ps}
    ollama = [{"name": m.get("name") or m.get("model"), "size": int(m.get("size") or 0),
               "loaded": (m.get("name") or m.get("model")) in loaded} for m in ollama_tags]
    img_count, img_bytes = _scan_images(images_dir)
    comfy_bytes = sum(r["size"] or 0 for r in rows)
    ollama_bytes = sum(m["size"] for m in ollama)
    return {
        "disk": {"comfy_gb": _gb(comfy_bytes), "ollama_gb": _gb(ollama_bytes), "images_gb": _gb(img_bytes),
                 "total_gb": _gb(comfy_bytes + ollama_bytes + img_bytes)},
        "comfy_source": source, "comfy": rows, "missing": missing,
        "ollama_online": ollama_online, "ollama": ollama,
        "images": {"count": img_count, "size": img_bytes},
    }


def _models(resp: httpx.Response) -> list[dict]:
    """Ollama /api/tags|ps govdesini guvenli bicimde {name,size} listesine cevirir; bozuksa ValueError."""
    data = resp.json()
    if not isinstance(data, dict):
        raise ValueError("beklenmeyen Ollama yaniti")
    models = data.get("models")
    out = []
    for m in models if isinstance(models, list) else []:
        if not isinstance(m, dict):
            continue
        name = m.get("name") or m.get("model")
        if not isinstance(name, str) or not name:
            continue
        size = m.get("size")
        out.append({"name": name, "size": size if isinstance(size, int) and size > 0 else 0})
    return out


async def _fetch_ollama() -> tuple[bool, list[dict], list[dict]]:
    try:
        async with httpx.AsyncClient(timeout=5.0) as c:
            r = await c.get(f"{config.OLLAMA_HOST}/api/tags")
            r.raise_for_status()
            tags = _models(r)
            try:
                rp = await c.get(f"{config.OLLAMA_HOST}/api/ps")
                rp.raise_for_status()
                ps = _models(rp)
            except (httpx.HTTPError, ValueError):
                ps = []
        return True, tags, ps
    except (httpx.HTTPError, ValueError):
        return False, [], []


async def _fetch_comfy_names() -> dict[str, list[str]] | None:
    comfy = ComfyClient()
    if not await comfy.health():
        return None
    out: dict[str, list[str]] = {}
    for listing, folder in _API_FOLDERS.items():
        try:
            names = await comfy.list_models(listing)
        except (ComfyError, ValueError, TypeError):
            continue
        known = out.setdefault(folder, [])
        known += [n for n in (x.replace("\\", "/") for x in names) if n not in known]
    return out


async def gather_storage() -> dict:
    mount = Path(config.COMFY_MODELS_DIR) if config.COMFY_MODELS_DIR else None
    try:
        mounted = bool(mount) and mount.is_dir() and any(mount.iterdir())
    except OSError:
        mounted = False
    online, tags, ps = await _fetch_ollama()
    names = None if mounted else await _fetch_comfy_names()
    return await asyncio.to_thread(
        build_report, comfy_dir=mount if mounted else None, comfy_names=names,
        ollama_tags=tags, ollama_ps=ps, images_dir=config.IMAGES_DIR, ollama_online=online)
