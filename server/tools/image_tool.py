"""generate_image / edit_image araclari — istegi gorsel uretim kuyruguna alir, hemen doner.
Gorsel, asistan mesajinin altinda kart olarak (job_id ile) gosterilir."""
import asyncio
import uuid
from pathlib import Path

from sqlalchemy import select

from .. import config, database
from ..database import GeneratedImage, ImageUpload, User
from ..services import image_jobs, image_store
from ..services.comfy_client import ComfyClient
from ..services.image_perms import can_generate, can_nsfw, can_use_preset
from ..services.image_presets import ASPECTS, EDIT_PRESET, QUALITIES
from . import ToolSpec, register_tool
from .context import tool_context

_PRESETS = ["auto", "zimage", "qwen", "qwen21"]
# Kaynak olarak kullanilabilecek is durumlari. queued/running: ayni turda once
# uretilip hemen duzenlenen gorsel ("ciz, sonra mavi yap"); kuyruk FIFO oldugu icin
# duzenleme isi islendiginde kaynak bitmis olur.
_SOURCE_STATES = ("queued", "running", "done")

# Testlerde degistirilir
comfy_factory = ComfyClient


async def _run(args: dict):
    ctx = tool_context.get()
    if not ctx or not ctx.get("user_id"):
        return "Görsel üretimi yalnızca sohbet içinde kullanılabilir."
    if not config.IMAGE_GEN_ENABLED:
        return "Görsel üretim sunucuda kapalı."
    args = args or {}
    request = str(args.get("request") or "").strip()
    if not request:
        return "Boş görsel isteği."
    preset = args.get("preset") if args.get("preset") in _PRESETS else "auto"
    aspect = args.get("aspect") if args.get("aspect") in ASPECTS else None
    async with database.async_session_maker() as s:
        user = await s.get(User, ctx["user_id"])
    if user is None or not can_generate(user):
        return ("Bu kullanıcı için görsel üretimi kapalı; kullanıcıya yöneticiden "
                "izin istemesini söyle.")
    if not can_use_preset(user, preset):
        if preset == "auto":
            return ("Bu kullanıcının hiçbir görsel modeli için izni yok; kullanıcıya "
                    "yöneticiden izin istemesini söyle.")
        return ("Bu kullanıcının seçtiği görsel modeli için izni yok; 'auto' kullan ya da "
                "kullanıcıya yöneticiden izin istemesini söyle.")
    # ComfyUI kapaliysa is olusturma (sohbet modeli bosuna bellekten atilmasin).
    try:
        healthy = await comfy_factory().health()
    except Exception:  # noqa: BLE001
        healthy = False
    if not healthy:
        return ("Görsel motoru (ComfyUI) şu an çalışmıyor; kullanıcıya görsel "
                "üretilemediğini söyle.")
    job_id = await image_jobs.enqueue(
        user_id=user.id, chat_id=ctx.get("chat_id"), request=request, preset=preset,
        aspect=aspect, allow_nsfw=can_nsfw(user),
    )
    return {
        "text": (f"Görsel üretimi kuyruğa alındı (iş {job_id}). Görsel bu mesajın altında "
                 "otomatik görünecek. Kullanıcıya kısaca ne çizildiğini söyle; görsel için "
                 "link ya da markdown resim etiketi YAZMA."),
        "sources": [],
        "images": [{"job_id": job_id, "title": request[:80]}],
    }


async def _upload_attached(user_id: int, path: str) -> str:
    """Sohbete eklenen fotografi duzenleme kaynagi (ImageUpload) olarak kaydeder."""
    data = await asyncio.to_thread(Path(path).read_bytes)
    upload_id = uuid.uuid4().hex
    rel, w, h = await asyncio.to_thread(image_store.save_upload, user_id, upload_id, data)
    async with database.async_session_maker() as s:
        s.add(ImageUpload(id=upload_id, user_id=user_id, file_path=rel, width=w, height=h))
        await s.commit()
    return upload_id


async def _resolve_source(ctx: dict, user_id: int, image_id: str) -> dict | str:
    """Duzenlenecek kaynak: {"kind","id"} ya da modele donecek hata metni.

    Oncelik: acik image_id > bu mesaja eklenen fotograf > sohbetteki son gorsel.
    Sahiplik her zaman dogrulanir (baskasinin gorseli duzenlenmez).
    """
    async with database.async_session_maker() as s:
        if image_id:
            row = await s.get(GeneratedImage, image_id)
            if row is None or row.user_id != user_id or row.status not in _SOURCE_STATES:
                return (f"'{image_id}' kimlikli görsel bulunamadı ya da üretilemedi. "
                        "image_id'yi boş bırakarak sohbetteki son görseli düzenleyebilirsin.")
            return {"kind": "image", "id": row.id}
    path = ctx.get("attached_image_path")
    if path:
        try:
            return {"kind": "upload", "id": await _upload_attached(user_id, path)}
        except (OSError, image_store.UploadError) as e:
            return f"Eklenen dosya düzenlenemiyor: {e}"
    chat_id = ctx.get("chat_id")
    if chat_id:
        async with database.async_session_maker() as s:
            row = (await s.execute(
                select(GeneratedImage)
                .where(GeneratedImage.user_id == user_id, GeneratedImage.chat_id == chat_id,
                       GeneratedImage.status.in_(_SOURCE_STATES))
                .order_by(GeneratedImage.created_at.desc())
                .limit(1)
            )).scalar_one_or_none()
        if row is not None:
            return {"kind": "image", "id": row.id}
    return ("Düzenlenecek görsel yok: bu sohbette üretilmiş bir görsel ya da mesaja eklenmiş "
            "bir fotoğraf bulunamadı. Kullanıcıdan düzenlenecek görseli eklemesini iste.")


async def _run_edit(args: dict):
    ctx = tool_context.get()
    if not ctx or not ctx.get("user_id"):
        return "Görsel düzenleme yalnızca sohbet içinde kullanılabilir."
    if not config.IMAGE_GEN_ENABLED:
        return "Görsel üretim sunucuda kapalı."
    args = args or {}
    instruction = str(args.get("instruction") or "").strip()
    if not instruction:
        return "Boş düzenleme talimatı."
    quality = args.get("quality") if args.get("quality") in QUALITIES else "quality"
    image_id = str(args.get("image_id") or "").strip()
    async with database.async_session_maker() as s:
        user = await s.get(User, ctx["user_id"])
    if user is None or not can_generate(user):
        return ("Bu kullanıcı için görsel üretimi kapalı; kullanıcıya yöneticiden "
                "izin istemesini söyle.")
    if not can_use_preset(user, EDIT_PRESET):
        return ("Bu kullanıcının görsel düzenleme modeli için izni yok; kullanıcıya "
                "yöneticiden izin istemesini söyle.")
    try:
        healthy = await comfy_factory().health()
    except Exception:  # noqa: BLE001
        healthy = False
    if not healthy:
        return ("Görsel motoru (ComfyUI) şu an çalışmıyor; kullanıcıya görselin "
                "düzenlenemediğini söyle.")
    source = await _resolve_source(ctx, user.id, image_id)
    if isinstance(source, str):
        return source
    job_id = await image_jobs.enqueue(
        user_id=user.id, chat_id=ctx.get("chat_id"), request=instruction, quality=quality,
        allow_nsfw=can_nsfw(user), mode="edit", sources=[source],
    )
    try:
        from ..auth_v2 import audit
        await audit("image_edit", user_id=user.id, detail=f"chat {source['kind']}:{source['id']}")
    except Exception:  # noqa: BLE001 - denetim kaydi isi engellemez
        pass
    return {
        "text": (f"Görsel düzenlemesi kuyruğa alındı (iş {job_id}). Düzenlenmiş görsel bu mesajın "
                 "altında otomatik görünecek. Kullanıcıya kısaca neyin değiştirileceğini söyle; "
                 "link ya da markdown resim etiketi YAZMA."),
        "sources": [],
        "images": [{"job_id": job_id, "title": instruction[:80]}],
    }


register_tool(ToolSpec(
    name="generate_image",
    description=(
        "Kullanıcı SIFIRDAN yeni bir görsel/resim/fotoğraf/çizim/poster üretilmesini "
        "istediğinde kullan. Var olan bir görseli (önceki üretilen görsel ya da kullanıcının "
        "eklediği fotoğraf) değiştirmek için bunu DEĞİL edit_image'ı kullan. "
        "'request' alanına kullanıcının isteğini OLDUĞU GİBİ, tüm detaylarıyla ve "
        "değiştirmeden aktar; prompt'u sen yazma, ayrı bir uzman model yazacak."
    ),
    parameters={
        "type": "object",
        "properties": {
            "request": {"type": "string",
                        "description": "Kullanıcının görsel isteği, kendi kelimeleriyle ve eksiksiz."},
            "preset": {"type": "string", "enum": _PRESETS,
                       "description": "Kullanıcı özellikle istemediyse 'auto'."},
            "aspect": {"type": "string", "enum": list(ASPECTS),
                       "description": "İsteğe bağlı en-boy oranı."},
        },
        "required": ["request"],
    },
    run=_run,
))


register_tool(ToolSpec(
    name="edit_image",
    description=(
        "Var olan bir görseli DÜZENLER: renk/nesne/arka plan/stil değiştirme, bir şey ekleme "
        "ya da silme ('bunu mavi yap', 'arka planı gece yap', 'gözlük ekle'). Kaynak: "
        "image_id verilirse o görsel; verilmezse kullanıcının bu mesaja eklediği fotoğraf, "
        "o da yoksa bu sohbette en son üretilen/düzenlenen görsel. 'instruction' alanına "
        "kullanıcının düzenleme isteğini OLDUĞU GİBİ aktar."
    ),
    parameters={
        "type": "object",
        "properties": {
            "instruction": {"type": "string",
                            "description": "Kullanıcının düzenleme isteği, kendi kelimeleriyle."},
            "image_id": {"type": "string",
                         "description": ("İsteğe bağlı: düzenlenecek görselin kimliği "
                                         "(sohbette '[Üretilen görsel: … | id: …]' olarak görünür). "
                                         "Son görsel ya da eklenen fotoğraf için boş bırak.")},
            "quality": {"type": "string", "enum": list(QUALITIES),
                        "description": "Kullanıcı özellikle istemediyse 'quality'."},
        },
        "required": ["instruction"],
    },
    run=_run_edit,
))
