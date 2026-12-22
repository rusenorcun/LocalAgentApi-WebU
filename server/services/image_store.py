"""Uretilen gorsellerin diskte saklanmasi: DATA_DIR/images/<user_id>/<job_id>.png + .webp
(videoda <job_id>.mp4 + kapak karesinden .webp)"""
import io
import os
import uuid
from pathlib import Path

from PIL import Image, ImageOps

from .. import config

THUMB_EDGE = 384
PREVIEW_EDGE = 1024


def _root() -> Path:
    return config.IMAGES_DIR


def _save_thumb(png: bytes, tp: Path) -> tuple[int, int]:
    with Image.open(io.BytesIO(png)) as im:
        size = im.size
        thumb = im.convert("RGB")
        thumb.thumbnail((THUMB_EDGE, THUMB_EDGE))
        thumb.save(tp, "WEBP", quality=82)
    return size


def save(user_id: int, job_id: str, png: bytes) -> tuple[str, str, int, int]:
    d = _root() / str(int(user_id))
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{job_id}.png"
    p.write_bytes(png)
    tp = d / f"{job_id}.webp"
    w, h = _save_thumb(png, tp)
    return (p.relative_to(config.DATA_DIR).as_posix(),
            tp.relative_to(config.DATA_DIR).as_posix(), w, h)


def save_video(user_id: int, job_id: str, mp4: bytes, poster_png: bytes) -> tuple[str, str, int, int]:
    """MP4'u ve kapak karesinden webp kucuk gorseli yazar; w/h kapaktan okunur."""
    d = _root() / str(int(user_id))
    d.mkdir(parents=True, exist_ok=True)
    p, tp = d / f"{job_id}.mp4", d / f"{job_id}.webp"
    w, h = _save_thumb(poster_png, tp)   # once kapak: bozuksa sahipsiz MP4 kalmaz
    p.write_bytes(mp4)
    return (p.relative_to(config.DATA_DIR).as_posix(),
            tp.relative_to(config.DATA_DIR).as_posix(), w, h)


def is_video(rel: str | None) -> bool:
    return bool(rel) and rel.lower().endswith(".mp4")


def resolve(rel: str) -> Path:
    p = (config.DATA_DIR / rel).resolve()
    if not p.is_relative_to(_root().resolve()):
        raise ValueError("gecersiz gorsel yolu")
    return p


def ensure_preview(rel_png: str) -> Path:
    """Dis istemciler icin hafif onizleme (<job>.preview.webp). Ilk istekte uretilir, sonra onbellekten gelir."""
    if is_video(rel_png):
        raise ValueError("video icin gorsel onizlemesi uretilmez")
    src = resolve(rel_png)
    dst = src.with_suffix(".preview.webp")
    if dst.exists():
        return dst
    # Es zamanli istekler birbirinin gecici dosyasini bozmasin: her cagri kendi tmp'sini kullanir.
    tmp = dst.with_name(f"{dst.stem}.{uuid.uuid4().hex}.tmp")
    try:
        with Image.open(src) as im:
            small = im.convert("RGB")
            small.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE))
            small.save(tmp, "WEBP", quality=80, method=4)
        try:
            os.replace(tmp, dst)
        except OSError:
            if not dst.exists():      # baska bir istek bu arada yazmis olabilir (Windows: hedef acikken PermissionError)
                raise
    finally:
        tmp.unlink(missing_ok=True)
    return dst


def delete(*rels: str | None) -> None:
    for rel in rels:
        if not rel:
            continue
        try:
            p = resolve(rel)
            p.unlink(missing_ok=True)
            if p.suffix == ".png":
                p.with_suffix(".preview.webp").unlink(missing_ok=True)
        except ValueError:
            pass


class UploadError(ValueError):
    pass


def save_upload(user_id: int, upload_id: str, data: bytes) -> tuple[str, int, int]:
    """Duzenleme kaynagini dogrular ve PNG olarak yeniden kodlar (EXIF/metadata atilir).

    DATA_DIR/images/<user>/uploads/<id>.png -> (DATA_DIR'e gore yol, w, h)
    """
    if len(data) > config.IMAGE_UPLOAD_MAX_BYTES:
        raise UploadError("Dosya çok büyük")
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ("PNG", "JPEG", "WEBP"):
                raise UploadError("Yalnız PNG, JPEG veya WebP yüklenebilir")
            w, h = im.size
            if w * h > config.IMAGE_UPLOAD_MAX_PIXELS:
                raise UploadError("Görsel çözünürlüğü çok yüksek")
            if min(w, h) < 64:
                raise UploadError("Görsel çok küçük (en az 64 piksel)")
            im = ImageOps.exif_transpose(im)  # telefon fotograflarinin yonu
            im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
            d = _root() / str(int(user_id)) / "uploads"
            d.mkdir(parents=True, exist_ok=True)
            p = d / f"{upload_id}.png"
            im.save(p, "PNG")  # metadata tasinmaz
            w, h = im.size
    except UploadError:
        raise
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise UploadError(f"Görsel okunamadı: {str(e)[:80]}")
    return p.relative_to(config.DATA_DIR).as_posix(), w, h


def read_png(rel: str) -> bytes:
    """Kaynak gorseli PNG olarak dondurur (alfa kanali beyaz zemine yatirilir)."""
    if is_video(rel):
        raise ValueError("video kaynak gorsel olamaz")
    p = resolve(rel)
    with Image.open(p) as im:
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.getchannel("A"))
            im = bg
        elif im.mode != "RGB":
            im = im.convert("RGB")
        buf = io.BytesIO()
        im.save(buf, "PNG")
        return buf.getvalue()
