import io

import pytest
from PIL import Image

from server import config
from server.services import image_store


def png_bytes(w=800, h=600):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()


def test_save_writes_png_and_webp_thumb():
    rel, thumb, w, h = image_store.save(5, "a" * 32, png_bytes())
    assert (w, h) == (800, 600)
    assert rel == f"images/5/{'a' * 32}.png" and thumb.endswith(".webp")
    with Image.open(config.DATA_DIR / thumb) as t:
        assert max(t.size) == image_store.THUMB_EDGE


def test_resolve_rejects_traversal():
    with pytest.raises(ValueError):
        image_store.resolve("images/../chat.db")


def test_delete_removes_files_and_ignores_missing():
    rel, thumb, _, _ = image_store.save(5, "b" * 32, png_bytes())
    image_store.delete(rel, thumb, None, "images/5/yok.png")
    assert not (config.DATA_DIR / rel).exists()


def _png(w, h):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()


def test_ensure_preview_resizes_and_caches():
    rel, _thumb, _w, _h = image_store.save(1, "p" * 32, _png(2400, 1200))
    p = image_store.ensure_preview(rel)
    assert p.name == ("p" * 32) + ".preview.webp"
    with Image.open(p) as im:
        assert im.format == "WEBP" and max(im.size) == 1024
    m = p.stat().st_mtime_ns
    assert image_store.ensure_preview(rel) == p and p.stat().st_mtime_ns == m


def test_ensure_preview_does_not_upscale():
    rel, *_ = image_store.save(1, "q" * 32, _png(300, 200))
    with Image.open(image_store.ensure_preview(rel)) as im:
        assert im.size == (300, 200)


def test_delete_also_removes_preview():
    rel, thumb, _w, _h = image_store.save(1, "r" * 32, _png(64, 64))
    p = image_store.ensure_preview(rel)
    assert p.exists()
    image_store.delete(rel, thumb)
    assert not p.exists() and not image_store.resolve(rel).exists()


def test_ensure_preview_rejects_path_outside_images_dir():
    with pytest.raises(ValueError):
        image_store.ensure_preview("../../etc/passwd.png")


def test_ensure_preview_is_safe_under_concurrency():
    # Ayni gecici dosya adi paylasildiginda es zamanli istekler birbirini bozuyordu (404 / bozuk webp).
    from concurrent.futures import ThreadPoolExecutor
    rel, *_ = image_store.save(1, "c" * 32, _png(2400, 1200))
    with ThreadPoolExecutor(8) as ex:
        paths = list(ex.map(lambda _: image_store.ensure_preview(rel), range(24)))
    assert len({str(p) for p in paths}) == 1
    with Image.open(paths[0]) as im:
        im.load()
        assert max(im.size) == 1024
    assert not list(paths[0].parent.glob("*.tmp"))


def test_ensure_preview_cleans_up_when_source_is_corrupt():
    rel, *_ = image_store.save(1, "d" * 32, _png(64, 64))
    image_store.resolve(rel).write_bytes(b"not a png at all")
    with pytest.raises(OSError):
        image_store.ensure_preview(rel)
    d = image_store.resolve(rel).parent
    assert not list(d.glob("d" * 32 + "*.tmp")) and not list(d.glob("d" * 32 + ".preview.webp"))


def test_ensure_preview_handles_rgba_and_palette_and_16bit():
    for mode in ("RGBA", "P", "LA", "I;16"):
        buf = io.BytesIO()
        Image.new(mode, (50, 40)).save(buf, "PNG")
        rel, *_ = image_store.save(2, f"{mode.replace(';', '')}".ljust(32, "x"), buf.getvalue())
        with Image.open(image_store.ensure_preview(rel)) as im:
            assert im.size == (50, 40), mode


# ── Duzenleme yuklemeleri ─────────────────────────────────────────────────────
import io as _io  # noqa: E402

import pytest as _pytest  # noqa: E402
from PIL import Image as _Image  # noqa: E402

from server import config as _config  # noqa: E402
from server.services import image_store as _store  # noqa: E402


def _img_bytes(fmt="JPEG", size=(200, 100), mode="RGB", exif=False):
    buf = _io.BytesIO()
    im = _Image.new(mode, size, (200, 10, 10) if mode == "RGB" else (200, 10, 10, 128))
    kw = {}
    if exif:
        e = _Image.Exif()
        e[0x0112] = 6        # Orientation: 90 derece dondur
        e[0x010F] = "Kamera"  # Make
        kw["exif"] = e.tobytes()
    im.save(buf, fmt, **kw)
    return buf.getvalue()


def test_save_upload_reencodes_png_strips_exif_and_applies_orientation():
    rel, w, h = _store.save_upload(1, "u1", _img_bytes(exif=True))
    p = _config.DATA_DIR / rel
    assert rel.endswith("uploads/u1.png") and p.exists()
    with _Image.open(p) as im:
        assert im.format == "PNG" and (w, h) == im.size == (100, 200)
        assert not im.getexif() and "exif" not in im.info


def test_save_upload_rejects_bad_inputs(monkeypatch):
    with _pytest.raises(_store.UploadError):
        _store.save_upload(1, "u2", b"not an image")
    with _pytest.raises(_store.UploadError):
        _store.save_upload(1, "u3", _img_bytes("GIF"))
    with _pytest.raises(_store.UploadError):
        _store.save_upload(1, "u4", _img_bytes(size=(32, 32)))
    monkeypatch.setattr(_config, "IMAGE_UPLOAD_MAX_PIXELS", 1000)
    with _pytest.raises(_store.UploadError):
        _store.save_upload(1, "u5", _img_bytes())


def test_read_png_flattens_alpha_to_rgb():
    rel, _, _ = _store.save_upload(1, "u6", _img_bytes("PNG", mode="RGBA"))
    with _Image.open(_io.BytesIO(_store.read_png(rel))) as im:
        assert im.mode == "RGB" and im.format == "PNG"


def test_save_video_writes_mp4_and_poster_thumb_and_delete_removes_both():
    rel, thumb, w, h = _store.save_video(1, "v1", b"MP4DATA", _img_bytes("PNG", size=(832, 448)))
    assert (rel, thumb, w, h) == ("images/1/v1.mp4", "images/1/v1.webp", 832, 448)
    assert _store.resolve(rel).read_bytes() == b"MP4DATA"
    with _Image.open(_store.resolve(thumb)) as im:
        assert im.format == "WEBP" and max(im.size) <= _store.THUMB_EDGE
    for fn in (_store.ensure_preview, _store.read_png):
        with _pytest.raises(ValueError):
            fn(rel)
    _store.delete(rel, thumb)
    assert not _store.resolve(rel).exists() and not _store.resolve(thumb).exists()


def test_save_video_with_broken_poster_leaves_no_mp4():
    with _pytest.raises(OSError):
        _store.save_video(1, "v2", b"MP4DATA", b"bozuk")
    assert not _store.resolve("images/1/v2.mp4").exists()
