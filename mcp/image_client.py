"""LocalAgent gorsel uretim API'sinin istemci cekirdegi (FastMCP'den bagimsiz; test edilebilir).

Ortam degiskenleri:
  LOCALAGENT_API_BASE  (vars. http://127.0.0.1:9000)
  LOCALAGENT_API_KEY   (loc_... kisisel API anahtari; yoksa arac "yapilandirilmamis" doner)
  IMAGE_SAVE_ROOTS     (yazmaya izin verilen kok klasorler, isletim sistemi yol ayiricisiyla;
                        bos = dosya yazma KAPALI)
"""
import base64
import os
import re
from dataclasses import dataclass
from pathlib import Path

import httpx

API_PREFIX = "/api/v2/openai/v1/images"
NOT_CONFIGURED = "Görsel üretimi yapılandırılmamış: LOCALAGENT_API_KEY tanımlı değil."
_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosucgiosu")


def slugify(text: str, max_len: int = 48) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.translate(_TR).lower()).strip("-")[:max_len].strip("-")
    return s or "image"


def save_roots() -> list[Path]:
    raw = os.getenv("IMAGE_SAVE_ROOTS", "")
    return [Path(p).expanduser().resolve() for p in raw.split(os.pathsep) if p.strip()]


def safe_save_dir(save_dir: str) -> Path:
    roots = save_roots()
    if not roots:
        raise ValueError("Dosya yazma kapalı: IMAGE_SAVE_ROOTS tanımlı değil.")
    p = Path(save_dir).expanduser()
    for root in roots:
        cand = (p if p.is_absolute() else root / p).resolve()
        if cand.is_relative_to(root):
            return cand
    raise ValueError("save_dir izin verilen klasörlerin dışında.")


def write_unique(directory: Path, slug: str, seed, data: bytes) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    base = f"{slug}-{seed}"
    n = 1
    while True:
        p = directory / (f"{base}.png" if n == 1 else f"{base}-{n}.png")
        try:
            with open(p, "xb") as f:      # 'x': var olanin ustune asla yazma
                f.write(data)
            return p
        except FileExistsError:
            n += 1


@dataclass
class ImageResult:
    text: str
    preview: bytes | None = None
    saved_path: Path | None = None


def _detail(r: httpx.Response) -> str:
    try:
        d = r.json().get("detail")
    except Exception:  # noqa: BLE001
        d = None
    return str(d) if d else r.text[:200]


async def generate(prompt: str, *, preset: str = "auto", aspect: str | None = None,
                   quality: str = "quality", delivery: str | None = None,
                   save_dir: str | None = None, transport=None) -> ImageResult:
    key = os.getenv("LOCALAGENT_API_KEY", "").strip()
    if not key:
        return ImageResult(NOT_CONFIGURED)
    base = os.getenv("LOCALAGENT_API_BASE", "http://127.0.0.1:9000").rstrip("/")
    target = None
    if save_dir:
        try:
            target = safe_save_dir(save_dir)
        except ValueError as e:
            return ImageResult(f"Hata: {e}")        # hicbir sey uretilmez / yazilmaz
    body = {"prompt": prompt, "preset": preset, "quality": quality, "wait": True, "wait_timeout_s": 840}
    if aspect:
        body["aspect"] = aspect
    if delivery:
        body["delivery"] = delivery
    headers = {"Authorization": f"Bearer {key}"}
    timeout = httpx.Timeout(connect=10.0, read=900.0, write=30.0, pool=10.0)
    saved = None
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as c:
            r = await c.post(f"{base}{API_PREFIX}/generations", json=body, headers=headers)
            if r.status_code != 200:
                return ImageResult(f"Görsel üretilemedi (HTTP {r.status_code}): {_detail(r)}")
            try:
                data = r.json()
                if not isinstance(data, dict):
                    raise ValueError("beklenmeyen yanit")
            except ValueError:
                return ImageResult(f"Görsel üretilemedi: sunucu geçersiz yanıt verdi ({r.text[:120]!r})")
            status = data.get("status")
            if status == "running":
                return ImageResult(f"Görsel hâlâ üretiliyor (iş {data.get('id')}); "
                                   f"{base}{API_PREFIX}/jobs/{data.get('id')} ile durumu sorgulayın.")
            if status != "done" or not data.get("url"):
                return ImageResult(f"Görsel üretilemedi: {data.get('error') or status}")
            full_url = f"{base}{data['url']}"
            lines = [f"Görsel hazır: {data.get('title') or prompt[:60]}",
                     f"URL: {full_url}",
                     f"Seed: {data.get('seed')} · preset: {data.get('preset')} · "
                     f"{data.get('width')}x{data.get('height')}"]
            if target is not None:
                fr = await c.get(full_url, headers=headers)
                fr.raise_for_status()
                saved = write_unique(target, slugify(prompt), data.get("seed"), fr.content)
                lines.append(f"Kaydedildi: {saved}")
    except httpx.HTTPError as e:
        return ImageResult(f"Görsel servisine ulaşılamadı: {e}")
    except OSError as e:
        return ImageResult(f"Dosya yazılamadı: {e}")
    preview = None
    if data.get("preview_b64"):
        try:
            preview = base64.b64decode(data["preview_b64"], validate=True)
        except ValueError:                       # bozuk onizleme metni bozmasin: yol/URL yine doner
            preview = None
    return ImageResult("\n".join(lines), preview, saved)
