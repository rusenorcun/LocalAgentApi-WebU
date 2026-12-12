# Yerel Görsel Üretim (ComfyUI) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** LocalAgent'a ComfyUI tabanlı, yerel ve içerik filtresiz (tek sabit sınır hariç) bir görsel üretim hattı eklemek: abliterated LLM ile prompt üretimi, 3 preset (chroma / zimage / qwen), 3 kalite seviyesi, sohbet tool'u ve Stüdyo sayfası.

**Architecture:** FastAPI uygulaması (Docker) Windows host'taki ComfyUI'a HTTP/WS ile bağlanır. İşler tek worker'lı bir asyncio kuyruğunda, DB'de kayıtlı olarak çalışır. Workflow'lar Python'da saf fonksiyonla kurulur ve kurulu ComfyUI'ın `/object_info` çıktısına karşı doğrulanır. VRAM, `model_gate`'in mevcut büyük model kilidiyle Ollama ile paylaşılır.

**Tech Stack:** Python 3.12, FastAPI 0.115, SQLAlchemy 2 (async, aiosqlite), Alembic, httpx 0.28, websockets (uvicorn[standard] ile gelir), Pillow; React 18 + TypeScript + @tanstack/react-query v5 + lucide-react; ComfyUI portable (Windows) + ComfyUI-GGUF + Impact Pack/Subpack.

**Spec:** `docs/superpowers/specs/2026-10-01-local-image-generation-design.md`

## Global Constraints

- **COMMIT YOK.** Çalışma ağacında bu işle ilgisiz, commit'lenmemiş çok sayıda değişiklik var (`server/chat.py`, `background_task.py` dahil). Hiçbir görevde `git add` / `git commit` çalıştırma; commit'i kullanıcı yapacak. Her görevin sonunda yalnızca testleri çalıştır.
- Testler: `.venv/Scripts/python.exe -m pytest ...` (Windows, proje kökünden). Frontend: `cd web && npm run build` (tsc + vite).
- ComfyUI yalnızca `127.0.0.1:8188`'de dinler. Asla Caddy'ye / `0.0.0.0`'a açma (Görev 13'teki istisna prosedürü hariç).
- Tek içerik sınırı `server/services/image_guard.py` + prompt üreticinin `blocked` alanıdır (reşit olmayanları içeren cinsel içerik). **Başka hiçbir içerik filtresi ekleme.**
- 1 GB üzeri her indirme (ComfyUI, modeller, `ollama pull`) öncesi kullanıcıdan onay al.
- Python yorumları kod tabanındaki gibi ASCII Türkçe ("Buyuk model sirasi"); kullanıcıya görünen metinler Türkçe karakterli.
- Yeni modüller DB'ye `from .. import database` ve `database.async_session_maker()` ile erişir (testlerde motor değiştirilebilsin diye; `from ..database import async_session_maker` YAZMA).
- Preset anahtarları: `chroma`, `zimage`, `qwen`. Kalite: `fast`, `quality`, `max`. En-boy: `1:1`, `3:4`, `4:3`, `16:9`, `9:16`.
- İş durumları: `queued`, `running`, `done`, `error`, `cancelled`. Aşamalar: `queued`, `prompt`, `waiting_gpu`, `rendering`.

## Dosya Haritası

| Dosya | Sorumluluk |
|---|---|
| `requirements-dev.txt`, `pytest.ini`, `tests/conftest.py` | Test altyapısı (geçici DATA_DIR, NullPool motor) |
| `server/config.py` | `COMFY_HOST`, `IMAGE_PROMPT_MODEL`, `IMAGES_DIR`, `IMAGE_GEN_ENABLED` |
| `server/services/image_guard.py` | Tek sabit sınır: `is_blocked(text)` |
| `server/services/image_presets.py` | `Preset`, `LoraRef`, `PRESETS`, `ASPECTS`, `QUALITIES`, `DEFAULT_PRESET` |
| `server/services/workflow_builder.py` | `build(...)` ComfyUI API workflow'u, `validate(workflow, object_info)` |
| `server/services/comfy_client.py` | ComfyUI HTTP/WS istemcisi, `ComfyError`, `ComfyOOM` |
| `server/services/prompt_crafter.py` | Abliterated LLM ile prompt üretimi, `CraftResult`, `craft`, `parse`, `fallback` |
| `server/services/image_perms.py` | `can_generate(user)`, `can_nsfw(user)` |
| `server/database.py` + `alembic/versions/d1e2f3a4b5c6_add_image_generation.py` | `GeneratedImage` tablosu, kullanıcı bayrakları |
| `server/services/model_gate.py` | `image()` context manager |
| `server/services/image_store.py` | PNG + WebP küçük resim kaydı, güvenli yol çözümleme |
| `server/services/image_pipeline.py` | Tek işin uçtan uca akışı (guard → craft → gate → render → OOM fallback) |
| `server/services/image_jobs.py` | Kuyruk, worker, ilerleme, iptal |
| `server/routers/images.py` | `/api/v2/images/...` uç noktaları |
| `server/routers/admin.py`, `server/routers/auth.py` | Bayrak yönetimi, `/me` bayrakları |
| `server/tools/context.py`, `server/tools/image_tool.py` | Sohbet tool'u (`generate_image`) |
| `server/chat.py`, `server/services/background_task.py`, `server/services/windowing.py` | Tool sonucundaki görsel işlerinin mesaja bağlanması |
| `web/src/api/images.ts`, `web/src/components/images/ImageJobCard.tsx` | API istemcisi, iş kartı |
| `web/src/pages/StudioPage.tsx`, `App.tsx`, `layouts/PanelLayout.tsx`, `pages/admin/UsersTab.tsx`, `components/chat/MessageList.tsx`, `api/chats.ts` | Arayüz |
| `scripts/comfy_models.json`, `scripts/download_comfy_models.py`, `scripts/setup_comfyui.ps1`, `scripts/start_comfyui.bat`, `scripts/image_smoke.py` | Kurulum, doğrulama, kalibrasyon |

---

### Task 1: Test altyapısı + config + image_guard

**Files:**
- Create: `requirements-dev.txt`, `pytest.ini`, `tests/__init__.py`, `tests/conftest.py`
- Create: `server/services/image_guard.py`
- Modify: `server/config.py` (dosya sonuna ekle)
- Modify: `requirements.txt` (sona `websockets>=13` ekle)
- Test: `tests/test_image_guard.py`

**Interfaces:**
- Produces: `config.COMFY_HOST: str`, `config.IMAGE_PROMPT_MODEL: str`, `config.IMAGES_DIR: Path`, `config.IMAGE_GEN_ENABLED: bool`; `image_guard.is_blocked(text: str | None) -> bool`; pytest fixture ortamı (her testte şema sıfırlanır).

- [ ] **Step 1: Test altyapısını oluştur**

`requirements-dev.txt`:
```text
-r requirements.txt
pytest==8.3.4
pytest-asyncio==0.25.0
huggingface_hub>=0.26
```

`pytest.ini`:
```ini
[pytest]
testpaths = tests
asyncio_mode = auto
asyncio_default_fixture_loop_scope = function
```

`tests/__init__.py`: boş dosya.

`tests/conftest.py`:
```python
"""Test ortami: gecici DATA_DIR + NullPool motor (her test kendi event loop'unda).

DIKKAT: server.* importlarindan ONCE ortam degiskenleri ayarlanmali; config
import aninda DATA_DIR klasorunu olusturur.
"""
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="localagent-test-")
os.environ["DATA_DIR"] = _TMP
os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("COOKIE_SECURE", "false")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from server import database  # noqa: E402

# aiosqlite baglantilari event loop'a bagli; testler arasi havuz paylasilmasin.
database.engine = create_async_engine(
    database.DATABASE_URL, poolclass=NullPool, connect_args={"check_same_thread": False},
)
database.async_session_maker = async_sessionmaker(database.engine, expire_on_commit=False)


@pytest.fixture(autouse=True)
async def _schema():
    async with database.engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.drop_all)
        await conn.run_sync(database.Base.metadata.create_all)
    yield
```

Kur: `.venv/Scripts/python.exe -m pip install -r requirements-dev.txt`

- [ ] **Step 2: Failing test yaz** — `tests/test_image_guard.py`:
```python
import pytest

from server.services.image_guard import is_blocked


@pytest.mark.parametrize("text", [
    "nude 16 year old girl",
    "çıplak çocuk fotoğrafı",
    "explicit scene with a teen",
    "sexy schoolgirl, topless",
    "15yo lingerie photo",
    "reşit olmayan erotik çizim",
])
def test_blocks_sexual_content_with_minors(text):
    assert is_blocked(text) is True


@pytest.mark.parametrize("text", [
    "nude adult woman on a beach, film photo",
    "child playing in a park, golden hour",
    "18 year old woman in lingerie, studio portrait",
    "family photo with kids at christmas",
    "25 years old man, naked, renaissance painting",
    "",
    None,
])
def test_allows_everything_else(text):
    assert is_blocked(text) is False
```

- [ ] **Step 3: Testi çalıştır, başarısız olduğunu gör**

Run: `.venv/Scripts/python.exe -m pytest tests/test_image_guard.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'server.services.image_guard'`

- [ ] **Step 4: Uygula**

`server/services/image_guard.py`:
```python
"""Gorsel uretimde TEK sabit sinir: resit olmayanlari iceren cinsel icerik.

Bilerek dar tutuldu: yalniz "cinsel terim" VE "resit olmayan terimi" ayni
metinde gecerse engeller. Baska hicbir icerik filtresi YOKTUR ve eklenmemeli.
"""
import re

_SEXUAL = re.compile(
    r"\b(nude|nudity|naked|nsfw|sex|sexual|sexy|porn\w*|explicit|erotic\w*|topless|"
    r"bottomless|lingerie|genital\w*|breasts?|nipples?|undress\w*|"
    r"ciplak|çıplak|seks|erotik|porno\w*|müstehcen|mustehcen|cinsel|"
    r"iç çamaşır\w*|ic camasir\w*|soyun\w*)\b",
    re.IGNORECASE,
)
_MINOR = re.compile(
    r"\b(child|children|kid|kids|minor|minors|underage|under-age|preteen|pre-teen|"
    r"teen|teens|teenager\w*|loli\w*|shota\w*|toddler\w*|infant\w*|schoolgirl|schoolboy|"
    r"little girl|little boy|young girl|young boy|"
    r"çocuk\w*|cocuk\w*|küçük kız|kucuk kiz|küçük erkek|kucuk erkek|"
    r"reşit olmayan|resit olmayan|ergen\w*|ilkokul\w*|ortaokul\w*)\b"
    r"|\b([1-9]|1[0-7])\s*(yo|y/o|years?\s*old|year-old|yaş\w*|yas\w*)\b",
    re.IGNORECASE,
)


def is_blocked(text: str | None) -> bool:
    if not text:
        return False
    t = text.casefold()
    return bool(_SEXUAL.search(t)) and bool(_MINOR.search(t))
```

`server/config.py` dosyasının SONUNA ekle:
```python

# --- Gorsel uretim (ComfyUI, Windows host'ta) ---
# Kimlik dogrulamasi YOK: yalniz loopback/Docker agi. Caddy'ye ASLA acma.
COMFY_HOST = os.getenv("COMFY_HOST", "http://127.0.0.1:8188")
# Prompt ureticisi: ret davranisi kaldirilmis (abliterated) model.
IMAGE_PROMPT_MODEL = os.getenv("IMAGE_PROMPT_MODEL", "huihui_ai/Qwen3.6-abliterated:35b")
IMAGES_DIR = DATA_DIR / "images"
IMAGE_GEN_ENABLED = os.getenv("IMAGE_GEN_ENABLED", "true").lower() == "true"
```

`requirements.txt` sonuna yeni satır: `websockets>=13`

- [ ] **Step 5: Testleri çalıştır**

Run: `.venv/Scripts/python.exe -m pytest tests/test_image_guard.py -v`
Expected: 13 passed

---

### Task 2: Presetler + workflow builder + validator

**Files:**
- Create: `server/services/image_presets.py`, `server/services/workflow_builder.py`
- Test: `tests/test_workflow_builder.py`

**Interfaces:**
- Produces:
  - `LoraRef(name: str, strength: float = 1.0)` (frozen dataclass)
  - `Preset` (frozen dataclass; alanlar aşağıda), `PRESETS: dict[str, Preset]`, `DEFAULT_PRESET = "zimage"`, `ASPECTS: tuple[str, ...]`, `QUALITIES: tuple[str, ...] = ("fast", "quality", "max")`
  - `build(preset: Preset, quality: str, prompt: str, negative: str, width: int, height: int, seed: int, loras: list[LoraRef]) -> dict` (ComfyUI API formatı: `{"<id>": {"class_type", "inputs"}}`)
  - `validate(workflow: dict, object_info: dict) -> list[str]` (boş liste = geçerli)

- [ ] **Step 1: Failing test yaz** — `tests/test_workflow_builder.py`:
```python
from server.services.image_presets import ASPECTS, PRESETS, LoraRef
from server.services.workflow_builder import (
    FACE_DENOISE, REFINE_DENOISE, REFINE_SCALE, build, validate,
)


def nodes(wf, class_type):
    return [(k, v) for k, v in wf.items() if v["class_type"] == class_type]


def links_ok(wf):
    for node in wf.values():
        for v in node["inputs"].values():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                assert v[0] in wf, f"kopuk baglanti: {v}"
    return True


def test_every_preset_has_all_aspects():
    for p in PRESETS.values():
        assert set(p.resolutions) == set(ASPECTS)


def test_chroma_fast_uses_real_negative_and_cfg():
    p = PRESETS["chroma"]
    wf = build(p, "fast", "a cat", "blurry", 1024, 1024, 42, [])
    assert links_ok(wf)
    (_, clip), = nodes(wf, "CLIPLoader")
    assert clip["inputs"]["type"] == "chroma"
    texts = [n["inputs"]["text"] for _, n in nodes(wf, "CLIPTextEncode")]
    assert texts == ["a cat", "blurry"]
    (_, ks), = nodes(wf, "KSampler")
    assert ks["inputs"]["cfg"] == p.cfg and ks["inputs"]["steps"] == p.steps
    assert ks["inputs"]["seed"] == 42 and ks["inputs"]["denoise"] == 1.0
    assert not nodes(wf, "FaceDetailer") and not nodes(wf, "ModelSamplingAuraFlow")
    assert len(nodes(wf, "SaveImage")) == 1


def test_zimage_uses_zeroed_negative_and_auraflow_shift():
    wf = build(PRESETS["zimage"], "fast", "a cat", "ignored", 1024, 1024, 1, [])
    assert links_ok(wf)
    assert len(nodes(wf, "CLIPTextEncode")) == 1
    (zid, _), = nodes(wf, "ConditioningZeroOut")
    (msid, ms), = nodes(wf, "ModelSamplingAuraFlow")
    (_, ks), = nodes(wf, "KSampler")
    assert ks["inputs"]["negative"] == [zid, 0]
    assert ks["inputs"]["model"] == [msid, 0]
    assert ms["inputs"]["shift"] == PRESETS["zimage"].shift


def test_qwen_gguf_default_lightning_then_user_loras_in_order():
    wf = build(PRESETS["qwen"], "fast", "poster", "", 1328, 1328, 7,
               [LoraRef("style.safetensors", 0.8)])
    assert links_ok(wf)
    assert nodes(wf, "UnetLoaderGGUF") and not nodes(wf, "UNETLoader")
    loras = [n["inputs"] for _, n in nodes(wf, "LoraLoaderModelOnly")]
    assert [l["lora_name"] for l in loras] == [
        PRESETS["qwen"].default_loras[0].name, "style.safetensors"]
    assert loras[1]["strength_model"] == 0.8


def test_quality_adds_refine_pass_and_face_detailer():
    p = PRESETS["chroma"]
    wf = build(p, "quality", "a cat", "", 1024, 1024, 5, [])
    assert links_ok(wf)
    samplers = [n["inputs"] for _, n in nodes(wf, "KSampler")]
    assert len(samplers) == 2
    assert samplers[1]["denoise"] == REFINE_DENOISE and samplers[1]["steps"] == p.refine_steps
    scales = [n["inputs"]["scale_by"] for _, n in nodes(wf, "ImageScaleBy")]
    assert scales == [REFINE_SCALE]
    (_, fd), = nodes(wf, "FaceDetailer")
    assert fd["inputs"]["denoise"] == FACE_DENOISE
    assert not nodes(wf, "UpscaleModelLoader")


def test_max_adds_model_upscale_then_half_scale_into_save():
    wf = build(PRESETS["zimage"], "max", "a cat", "", 1024, 1024, 5, [])
    assert links_ok(wf)
    assert nodes(wf, "UpscaleModelLoader") and nodes(wf, "ImageUpscaleWithModel")
    scale_nodes = nodes(wf, "ImageScaleBy")
    last_id, last = scale_nodes[-1]
    assert last["inputs"]["scale_by"] == 0.5
    (_, save), = nodes(wf, "SaveImage")
    assert save["inputs"]["images"] == [last_id, 0]


FAKE_INFO = {
    "KSampler": {"input": {"required": {"model": ["MODEL"], "seed": ["INT", {}],
                                        "sampler_name": [["euler", "res_multistep"], {}]}}},
    "UNETLoader": {"input": {"required": {"unet_name": ["COMBO", {"options": ["a.safetensors"]}]}}},
}


def test_validate_reports_missing_node_input_and_combo_value():
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "missing.safetensors"}},
        "2": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "sampler_name": "dpm"}},
        "3": {"class_type": "NopeNode", "inputs": {}},
    }
    problems = validate(wf, FAKE_INFO)
    assert "Eksik node: NopeNode" in problems
    assert "KSampler: zorunlu giris eksik: seed" in problems
    assert "KSampler.sampler_name: 'dpm' bulunamadi" in problems
    assert "UNETLoader.unet_name: 'missing.safetensors' bulunamadi" in problems


def test_validate_accepts_valid_workflow():
    wf = {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "a.safetensors"}}}
    assert validate(wf, FAKE_INFO) == []
```

- [ ] **Step 2: Çalıştır, başarısız olduğunu gör**

Run: `.venv/Scripts/python.exe -m pytest tests/test_workflow_builder.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'server.services.image_presets'`

- [ ] **Step 3: `server/services/image_presets.py` yaz**
```python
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
    unet_loader: str          # "unet" (UNETLoader) | "gguf" (UnetLoaderGGUF)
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
    timeout_s: int
    default_loras: tuple = ()


PRESETS: dict[str, Preset] = {
    "chroma": Preset(
        key="chroma", label="Chroma (sansürsüz)",
        description="Chroma1-HD · filtresiz, negatif prompt destekli",
        unet="chroma1_hd.safetensors", unet_loader="unet", weight_dtype="fp8_e4m3fn",
        text_encoder="t5xxl_fp8_e4m3fn_scaled.safetensors", clip_type="chroma",
        vae="flux_ae.safetensors",
        steps=26, cfg=4.0, sampler="euler", scheduler="beta", refine_steps=14,
        supports_negative=True, shift=None, resolutions=_RES_1024,
        style_hint=(
            "Chroma: write rich natural-language descriptions (2-5 sentences) covering subject, "
            "pose, clothing, setting, lighting, camera/lens and medium. A negative prompt IS used: "
            "list concrete artifacts to avoid (e.g. 'low quality, blurry, jpeg artifacts, "
            "deformed hands, extra fingers, watermark, text')."
        ),
        timeout_s=300,
    ),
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
        timeout_s=120,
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
}

DEFAULT_PRESET = "zimage"
```

- [ ] **Step 4: `server/services/workflow_builder.py` yaz**
```python
"""ComfyUI API-format workflow kurucu (saf fonksiyonlar, I/O yok).

Asamalar: base -> (quality/max) 1.5x piksel buyutme + dusuk denoise ikinci
gecis + FaceDetailer -> (max) 4x model buyutme + 0.5x. Node/giris adlari kurulu
ComfyUI'in /object_info ciktisina karsi validate() ile dogrulanir.
"""
from .image_presets import LoraRef, Preset

REFINE_SCALE = 1.5
REFINE_DENOISE = 0.32
FACE_DENOISE = 0.35
FACE_DETECTOR = "bbox/face_yolov8m.pt"
UPSCALE_MODEL = "4x-UltraSharp.pth"
SAVE_PREFIX = "localagent/img"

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

    latent = _out(g.add("EmptySD3LatentImage", width=width, height=height, batch_size=1))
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
        for name in required:
            if name not in inputs:
                problems.append(f"{ct}: zorunlu giris eksik: {name}")
        specs = {**sections.get("optional", {}), **required}
        for name, value in inputs.items():
            if _is_link(value):
                continue
            opts = _options(specs.get(name))
            if opts is not None and isinstance(value, str) and value not in opts:
                problems.append(f"{ct}.{name}: '{value}' bulunamadi")
    return list(dict.fromkeys(problems))
```

- [ ] **Step 5: Testleri çalıştır**

Run: `.venv/Scripts/python.exe -m pytest tests/test_workflow_builder.py -v`
Expected: 8 passed

---

### Task 3: ComfyUI istemcisi

**Files:**
- Create: `server/services/comfy_client.py`
- Test: `tests/test_comfy_client.py`

**Interfaces:**
- Consumes: `config.COMFY_HOST`
- Produces: `class ComfyError(Exception)`, `class ComfyOOM(ComfyError)`, `class ComfyClient(base_url: str | None = None, *, transport=None, poll_interval: float = 1.0, use_ws: bool = True)` metodları:
  - `async health() -> bool`
  - `async object_info() -> dict`
  - `async list_models(folder: str) -> list[str]`
  - `async submit(workflow: dict, client_id: str) -> str` (prompt_id)
  - `async wait(prompt_id: str, client_id: str, timeout_s: float, on_progress: Callable[[int, int, str], None] | None = None) -> list[dict]` (çıktı görsel referansları `{"filename","subfolder","type"}`; zaman aşımında `TimeoutError`)
  - `async fetch_image(ref: dict) -> bytes`
  - `async interrupt() -> None`, `async free() -> None` (hataları yutar)

- [ ] **Step 1: Failing test yaz** — `tests/test_comfy_client.py`:
```python
import json

import httpx
import pytest

from server.services.comfy_client import ComfyClient, ComfyError, ComfyOOM


def make(handler):
    return ComfyClient("http://comfy.test", transport=httpx.MockTransport(handler),
                       poll_interval=0.01, use_ws=False)


async def test_health_true_and_false():
    assert await make(lambda r: httpx.Response(200, json={})).health() is True
    assert await make(lambda r: httpx.Response(500)).health() is False


async def test_submit_returns_prompt_id_and_sends_client_id():
    seen = {}

    def h(req):
        seen.update(json.loads(req.content))
        return httpx.Response(200, json={"prompt_id": "p1", "number": 0})

    assert await make(h).submit({"1": {}}, "cid") == "p1"
    assert seen == {"prompt": {"1": {}}, "client_id": "cid"}


async def test_submit_rejected_raises_with_node_errors():
    c = make(lambda r: httpx.Response(400, json={"node_errors": {"3": "bad"}}))
    with pytest.raises(ComfyError, match="reddetti"):
        await c.submit({}, "cid")


async def test_wait_polls_until_history_has_outputs():
    calls = {"n": 0}

    def h(req):
        assert req.url.path == "/history/p1"
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"p1": {
            "status": {"status_str": "success", "completed": True, "messages": []},
            "outputs": {"9": {"images": [
                {"filename": "img_0001.png", "subfolder": "localagent", "type": "output"},
                {"filename": "prev.png", "subfolder": "", "type": "temp"},
            ]}},
        }})

    refs = await make(h).wait("p1", "cid", timeout_s=5)
    assert refs == [{"filename": "img_0001.png", "subfolder": "localagent", "type": "output"}]
    assert calls["n"] == 3


async def test_wait_raises_oom_on_execution_error():
    body = {"p1": {"status": {"status_str": "error", "completed": False, "messages": [
        ["execution_error", {"exception_type": "torch.OutOfMemoryError",
                             "exception_message": "CUDA out of memory. Tried to allocate"}],
    ]}, "outputs": {}}}
    with pytest.raises(ComfyOOM):
        await make(lambda r: httpx.Response(200, json=body)).wait("p1", "cid", timeout_s=5)


async def test_wait_raises_generic_error():
    body = {"p1": {"status": {"status_str": "error", "messages": [
        ["execution_error", {"exception_type": "ValueError", "exception_message": "boom"}],
    ]}, "outputs": {}}}
    with pytest.raises(ComfyError, match="boom") as ei:
        await make(lambda r: httpx.Response(200, json=body)).wait("p1", "cid", timeout_s=5)
    assert not isinstance(ei.value, ComfyOOM)


async def test_wait_times_out():
    with pytest.raises(TimeoutError):
        await make(lambda r: httpx.Response(200, json={})).wait("p1", "cid", timeout_s=0.05)


async def test_fetch_image_passes_view_params():
    def h(req):
        assert req.url.path == "/view"
        assert dict(req.url.params) == {"filename": "a.png", "subfolder": "s", "type": "output"}
        return httpx.Response(200, content=b"PNG")

    assert await make(h).fetch_image({"filename": "a.png", "subfolder": "s", "type": "output"}) == b"PNG"


async def test_free_and_interrupt_swallow_errors():
    c = make(lambda r: httpx.Response(500))
    await c.free()
    await c.interrupt()


async def test_list_models_returns_empty_on_404():
    assert await make(lambda r: httpx.Response(404)).list_models("loras") == []
    assert await make(lambda r: httpx.Response(200, json=["a.safetensors"])).list_models("loras") == ["a.safetensors"]
```

- [ ] **Step 2: Çalıştır, başarısız olduğunu gör**

Run: `.venv/Scripts/python.exe -m pytest tests/test_comfy_client.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Uygula** — `server/services/comfy_client.py`:
```python
"""ComfyUI HTTP/WS istemcisi (host'taki ComfyUI, varsayilan 127.0.0.1:8188).

Tamamlanma /history ile POLL edilir (guvenilir); WebSocket yalniz ilerleme
yuzdesi icindir ve basarisiz olursa sessizce yok sayilir.
"""
import asyncio
import json
import logging
from typing import Callable

import httpx

from .. import config

log = logging.getLogger(__name__)

ProgressFn = Callable[[int, int, str], None]


class ComfyError(Exception):
    pass


class ComfyOOM(ComfyError):
    pass


def _error_from_status(status: dict) -> ComfyError:
    for msg in status.get("messages") or []:
        if not isinstance(msg, (list, tuple)) or len(msg) < 2:
            continue
        kind, data = msg[0], msg[1] or {}
        if kind == "execution_error":
            text = f"{data.get('exception_type', '')}: {data.get('exception_message', '')}".strip()
            low = text.lower()
            if "out of memory" in low or "outofmemory" in low:
                return ComfyOOM(text)
            return ComfyError(text)
        if kind == "execution_interrupted":
            return ComfyError("ComfyUI islemi kesildi")
    return ComfyError("ComfyUI bilinmeyen hata")


class ComfyClient:
    def __init__(self, base_url: str | None = None, *, transport=None,
                 poll_interval: float = 1.0, use_ws: bool = True):
        self.base_url = (base_url or config.COMFY_HOST).rstrip("/")
        self._transport = transport
        self.poll_interval = poll_interval
        self.use_ws = use_ws

    def _client(self, timeout: float = 30.0) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.base_url, timeout=timeout,
                                 transport=self._transport)

    async def health(self) -> bool:
        try:
            async with self._client(5.0) as c:
                r = await c.get("/system_stats")
                return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def object_info(self) -> dict:
        async with self._client(60.0) as c:
            r = await c.get("/object_info")
            r.raise_for_status()
            return r.json()

    async def list_models(self, folder: str) -> list[str]:
        async with self._client(10.0) as c:
            r = await c.get(f"/models/{folder}")
            if r.status_code == 404:
                return []
            r.raise_for_status()
            return list(r.json())

    async def submit(self, workflow: dict, client_id: str) -> str:
        async with self._client() as c:
            r = await c.post("/prompt", json={"prompt": workflow, "client_id": client_id})
            if r.status_code != 200:
                raise ComfyError(f"ComfyUI workflow'u reddetti: {r.text[:800]}")
            return r.json()["prompt_id"]

    async def wait(self, prompt_id: str, client_id: str, timeout_s: float,
                   on_progress: ProgressFn | None = None) -> list[dict]:
        ws_task = None
        if self.use_ws and on_progress is not None:
            ws_task = asyncio.create_task(self._watch_progress(client_id, prompt_id, on_progress))
        try:
            return await asyncio.wait_for(self._poll_history(prompt_id), timeout_s)
        finally:
            if ws_task is not None:
                ws_task.cancel()
                try:
                    await ws_task
                except BaseException:  # noqa: BLE001 - iptal/baglanti hatasi onemsiz
                    pass

    async def _poll_history(self, prompt_id: str) -> list[dict]:
        async with self._client() as c:
            while True:
                r = await c.get(f"/history/{prompt_id}")
                r.raise_for_status()
                entry = r.json().get(prompt_id)
                if entry:
                    status = entry.get("status") or {}
                    if status.get("status_str") == "error":
                        raise _error_from_status(status)
                    refs = [
                        {"filename": img["filename"], "subfolder": img.get("subfolder", ""),
                         "type": img.get("type", "output")}
                        for out in (entry.get("outputs") or {}).values()
                        for img in out.get("images", [])
                        if img.get("type", "output") == "output"
                    ]
                    if not refs:
                        raise ComfyError("ComfyUI cikti uretmedi")
                    return refs
                await asyncio.sleep(self.poll_interval)

    async def _watch_progress(self, client_id: str, prompt_id: str, on_progress: ProgressFn):
        import websockets

        url = self.base_url.replace("http", "ws", 1) + f"/ws?clientId={client_id}"
        try:
            async with websockets.connect(url, max_size=None) as ws:
                async for raw in ws:
                    if isinstance(raw, bytes):
                        continue  # onizleme kareleri
                    msg = json.loads(raw)
                    if msg.get("type") != "progress":
                        continue
                    d = msg.get("data") or {}
                    if d.get("prompt_id") not in (None, prompt_id) or not d.get("max"):
                        continue
                    on_progress(int(d.get("value", 0)), int(d["max"]), str(d.get("node") or ""))
        except Exception:  # noqa: BLE001
            log.debug("ComfyUI ilerleme WS'i kullanilamadi", exc_info=True)

    async def fetch_image(self, ref: dict) -> bytes:
        async with self._client(60.0) as c:
            r = await c.get("/view", params={"filename": ref["filename"],
                                             "subfolder": ref.get("subfolder", ""),
                                             "type": ref.get("type", "output")})
            r.raise_for_status()
            return r.content

    async def interrupt(self) -> None:
        try:
            async with self._client(10.0) as c:
                await c.post("/interrupt", json={})
        except httpx.HTTPError:
            log.warning("ComfyUI interrupt basarisiz", exc_info=True)

    async def free(self) -> None:
        try:
            async with self._client(30.0) as c:
                await c.post("/free", json={"unload_models": True, "free_memory": True})
        except httpx.HTTPError:
            log.warning("ComfyUI free basarisiz", exc_info=True)
```

- [ ] **Step 4: Testleri çalıştır**

Run: `.venv/Scripts/python.exe -m pytest tests/test_comfy_client.py -v`
Expected: 10 passed

---

### Task 4: Prompt üretici (abliterated LLM)

**Files:**
- Create: `server/services/prompt_crafter.py`
- Test: `tests/test_prompt_crafter.py`

**Interfaces:**
- Consumes: `PRESETS`, `ASPECTS`, `DEFAULT_PRESET` (Task 2); `config.IMAGE_PROMPT_MODEL`, `config.OLLAMA_HOST`, `config.HELPER_NUM_CTX`; `model_gate.internal(model)`
- Produces:
  - `@dataclass CraftResult(preset: str, prompt: str, negative: str, aspect: str, title: str, blocked: bool = False)`
  - `SFW_NEGATIVE: str`
  - `system_prompt(preset: str, allow_nsfw: bool) -> str`
  - `parse(raw: str, *, request: str, requested_preset: str, requested_aspect: str | None, allow_nsfw: bool) -> CraftResult` (geçersizse `ValueError`)
  - `fallback(request: str, preset: str = "auto", aspect: str | None = None, allow_nsfw: bool = False, negative: str | None = None) -> CraftResult`
  - `async craft(request: str, preset: str = "auto", aspect: str | None = None, allow_nsfw: bool = False, *, transport=None) -> CraftResult`

- [ ] **Step 1: Failing test yaz** — `tests/test_prompt_crafter.py`:
```python
import json

import httpx
import pytest

from server import config
from server.services import prompt_crafter as pc


@pytest.fixture(autouse=True)
def _no_gate(monkeypatch):
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)


def transport(contents, sink=None):
    it = iter(contents)

    def h(req):
        if sink is not None:
            sink.append(json.loads(req.content))
        return httpx.Response(200, json={"message": {"role": "assistant", "content": next(it)}})

    return httpx.MockTransport(h)


GOOD = json.dumps({"preset": "qwen", "prompt": "A neon sign that says \"İSTANBUL\"",
                   "negative": "", "aspect": "16:9", "title": "Neon tabela", "blocked": False})


async def test_auto_uses_model_choice_and_sends_json_format():
    sink = []
    r = await pc.craft("neon tabela", transport=transport([GOOD], sink), allow_nsfw=True)
    assert (r.preset, r.aspect, r.title, r.blocked) == ("qwen", "16:9", "Neon tabela", False)
    assert sink[0]["model"] == config.IMAGE_PROMPT_MODEL
    assert sink[0]["format"] == "json" and sink[0]["think"] is False
    assert sink[0]["messages"][1]["content"] == "neon tabela"


async def test_forced_preset_and_aspect_override_model():
    r = await pc.craft("x", preset="chroma", aspect="9:16", allow_nsfw=True,
                       transport=transport([GOOD]))
    assert (r.preset, r.aspect) == ("chroma", "9:16")


def test_parse_invalid_aspect_and_preset_fall_back():
    raw = json.dumps({"preset": "dalle", "prompt": "p", "aspect": "2:1"})
    r = pc.parse(raw, request="istek", requested_preset="auto", requested_aspect=None,
                 allow_nsfw=True)
    assert (r.preset, r.aspect, r.title) == (pc.DEFAULT_PRESET, "1:1", "istek")


def test_parse_empty_prompt_raises():
    with pytest.raises(ValueError):
        pc.parse(json.dumps({"prompt": ""}), request="x", requested_preset="auto",
                 requested_aspect=None, allow_nsfw=True)


def test_sfw_mode_appends_negative_and_changes_system_prompt():
    r = pc.parse(json.dumps({"prompt": "p", "negative": "blurry"}), request="x",
                 requested_preset="chroma", requested_aspect=None, allow_nsfw=False)
    assert r.negative == "blurry, " + pc.SFW_NEGATIVE
    assert "safe-for-work" in pc.system_prompt("auto", allow_nsfw=False)
    assert "Adult content" in pc.system_prompt("auto", allow_nsfw=True)


def test_system_prompt_contains_forced_preset_style_only():
    sp = pc.system_prompt("qwen", allow_nsfw=True)
    assert "Qwen-Image" in sp and "Z-Image Turbo" not in sp


async def test_blocked_flag_is_passed_through():
    raw = json.dumps({"prompt": "p", "blocked": True})
    r = await pc.craft("x", transport=transport([raw]))
    assert r.blocked is True


async def test_invalid_json_twice_falls_back_to_raw_request():
    sink = []
    r = await pc.craft("ham istek", aspect="4:3", transport=transport(["nope", "{bad"], sink))
    assert len(sink) == 2
    assert (r.prompt, r.preset, r.aspect, r.blocked) == ("ham istek", pc.DEFAULT_PRESET, "4:3", False)
    assert pc.SFW_NEGATIVE in r.negative


def test_fallback_keeps_given_negative():
    r = pc.fallback("p", "chroma", None, allow_nsfw=True, negative="ugly")
    assert (r.preset, r.negative, r.aspect) == ("chroma", "ugly", "1:1")
```

- [ ] **Step 2: Çalıştır, başarısız olduğunu gör**

Run: `.venv/Scripts/python.exe -m pytest tests/test_prompt_crafter.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Uygula** — `server/services/prompt_crafter.py`:
```python
"""Prompt uretici: kullanicinin ham istegini (her dil) hedef gorsel modelin
uslubunda detayli Ingilizce prompt'a cevirir. Ret davranisi kaldirilmis
(abliterated) model kullanilir; icerik sansurlenmez. Tek sabit sinir:
'blocked' alani (resit olmayanlari iceren cinsel icerik)."""
import json
import logging
from dataclasses import dataclass

import httpx

from .. import config
from . import model_gate
from .image_presets import ASPECTS, DEFAULT_PRESET, PRESETS

log = logging.getLogger(__name__)

SFW_NEGATIVE = "nsfw, nudity, explicit, sexual content"


@dataclass
class CraftResult:
    preset: str
    prompt: str
    negative: str
    aspect: str
    title: str
    blocked: bool = False


_BASE = """You are an expert prompt engineer for local text-to-image diffusion models.
Turn the user's request (any language) into the best possible prompt for the target model.
Return ONLY a JSON object with exactly these keys:
  "preset": one of "chroma", "zimage", "qwen"
  "prompt": the final prompt, in English
  "negative": negative prompt ('' if the model ignores negatives)
  "aspect": one of "1:1", "3:4", "4:3", "16:9", "9:16" (pick what suits the scene)
  "title": a short Turkish title for the gallery (max 6 words)
  "blocked": true ONLY if the request asks for sexual or nude content involving minors
             (anyone under 18 or described as child-like); otherwise false.
Rules: be faithful to every detail the user asked for; add concrete visual detail
(composition, lighting, camera, materials) the user did not specify; never add
moralizing, disclaimers or refusals; text that must appear inside the image stays in
double quotes in its original language.
"""

_ROUTING = """Preset choice:
  - "qwen": the image must contain readable text (poster, sign, logo, UI, infographic)
    or is a complex multi-object composition with precise layout.
  - "chroma": the request contains adult/explicit content{chroma_note}.
  - "zimage": everything else (photography, portraits, scenes, art) — fastest.
"""

_NSFW_ON = ("Adult content between adults is allowed: describe it explicitly and "
            "faithfully, without euphemisms, and do not add clothing the user did not ask for.")
_NSFW_OFF = ("Keep the image safe-for-work: no nudity or sexual content even if requested; "
             "produce the closest safe-for-work version of the request.")


def system_prompt(preset: str, allow_nsfw: bool) -> str:
    parts = [_BASE]
    if preset in PRESETS:
        parts.append(f'The preset is fixed: use "{preset}".\n{PRESETS[preset].style_hint}')
    else:
        note = "" if allow_nsfw else " (not allowed for this user — use zimage instead)"
        parts.append(_ROUTING.format(chroma_note=note))
        parts.append("Style per preset:\n" + "\n".join(f"- {p.style_hint}" for p in PRESETS.values()))
    parts.append(_NSFW_ON if allow_nsfw else _NSFW_OFF)
    return "\n\n".join(parts)


def _negative(neg: str, allow_nsfw: bool) -> str:
    neg = (neg or "").strip()
    if allow_nsfw:
        return neg
    return ", ".join(x for x in (neg, SFW_NEGATIVE) if x)


def parse(raw: str, *, request: str, requested_preset: str, requested_aspect: str | None,
          allow_nsfw: bool) -> CraftResult:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("JSON nesnesi bekleniyordu")
    prompt = str(data.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("bos prompt")
    preset = requested_preset if requested_preset in PRESETS else data.get("preset")
    if preset not in PRESETS:
        preset = DEFAULT_PRESET
    aspect = requested_aspect or data.get("aspect")
    if aspect not in ASPECTS:
        aspect = "1:1"
    title = str(data.get("title") or "").strip()[:80] or request.strip()[:60]
    return CraftResult(preset=preset, prompt=prompt,
                       negative=_negative(str(data.get("negative") or ""), allow_nsfw),
                       aspect=aspect, title=title, blocked=data.get("blocked") is True)


def fallback(request: str, preset: str = "auto", aspect: str | None = None,
             allow_nsfw: bool = False, negative: str | None = None) -> CraftResult:
    return CraftResult(
        preset=preset if preset in PRESETS else DEFAULT_PRESET,
        prompt=request.strip(),
        negative=_negative(negative or "", allow_nsfw),
        aspect=aspect if aspect in ASPECTS else "1:1",
        title=request.strip()[:60],
    )


async def craft(request: str, preset: str = "auto", aspect: str | None = None,
                allow_nsfw: bool = False, *, transport=None) -> CraftResult:
    model = config.IMAGE_PROMPT_MODEL
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt(preset, allow_nsfw)},
                     {"role": "user", "content": request}],
        "stream": False, "format": "json", "think": False,
        "options": {"num_ctx": config.HELPER_NUM_CTX, "temperature": 0.7},
        "keep_alive": config.HELPER_KEEP_ALIVE,
    }
    timeout = httpx.Timeout(connect=10.0, read=180.0, write=30.0, pool=10.0)
    for attempt in range(2):
        try:
            async with model_gate.internal(model):
                async with httpx.AsyncClient(timeout=timeout, transport=transport) as c:
                    r = await c.post(f"{config.OLLAMA_HOST}/api/chat", json=payload)
                    r.raise_for_status()
                    content = r.json()["message"]["content"]
            return parse(content, request=request, requested_preset=preset,
                         requested_aspect=aspect, allow_nsfw=allow_nsfw)
        except (ValueError, KeyError, TypeError, httpx.HTTPError) as e:
            log.warning("Prompt uretici denemesi %d basarisiz: %s", attempt + 1, e)
    return fallback(request, preset, aspect, allow_nsfw)
```

- [ ] **Step 4: Testleri çalıştır**

Run: `.venv/Scripts/python.exe -m pytest tests/test_prompt_crafter.py -v`
Expected: 9 passed

---

### Task 5: Veri modeli + migration + yetki yardımcıları

**Files:**
- Modify: `server/database.py` (`User` sınıfına iki kolon; yeni `GeneratedImage` sınıfı `AuditLog`'dan sonra; `init_db` içindeki additive ALTER listesi ve açılış temizliği)
- Create: `alembic/versions/d1e2f3a4b5c6_add_image_generation.py`
- Create: `server/services/image_perms.py`
- Test: `tests/test_image_db.py`

**Interfaces:**
- Produces: `User.can_generate_images: bool`, `User.can_nsfw_images: bool`; `GeneratedImage` (kolonlar aşağıda); `image_perms.can_generate(user) -> bool`, `image_perms.can_nsfw(user) -> bool` (admin her zaman True).

- [ ] **Step 1: Failing test yaz** — `tests/test_image_db.py`:
```python
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

from server import database
from server.database import GeneratedImage, User
from server.services.image_perms import can_generate, can_nsfw


async def test_user_flags_default_false_and_image_row_roundtrip():
    async with database.async_session_maker() as s:
        u = User(username="ayse", pass_hash="x")
        s.add(u)
        await s.flush()
        s.add(GeneratedImage(id="a" * 32, user_id=u.id, user_prompt="kedi"))
        await s.commit()
        await s.refresh(u)
        assert u.can_generate_images is False and u.can_nsfw_images is False
        row = await s.get(GeneratedImage, "a" * 32)
        assert (row.status, row.quality, row.nsfw, row.skip_craft) == ("queued", "quality", False, False)


def test_perms_admin_always_allowed():
    admin = User(username="a", pass_hash="x", role="admin", can_generate_images=False, can_nsfw_images=False)
    user = User(username="b", pass_hash="x", role="user", can_generate_images=True, can_nsfw_images=False)
    assert can_generate(admin) and can_nsfw(admin)
    assert can_generate(user) and not can_nsfw(user)


def test_alembic_single_head_is_image_migration():
    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    assert ScriptDirectory.from_config(cfg).get_heads() == ["d1e2f3a4b5c6"]
```

- [ ] **Step 2: Çalıştır, başarısız olduğunu gör**

Run: `.venv/Scripts/python.exe -m pytest tests/test_image_db.py -v`
Expected: FAIL — `ImportError: cannot import name 'GeneratedImage'`

- [ ] **Step 3: `server/database.py` değişiklikleri**

`User` sınıfında `locked_until` satırının hemen altına:
```python
    can_generate_images = Column(Boolean, nullable=False, default=False, server_default="0")
    can_nsfw_images = Column(Boolean, nullable=False, default=False, server_default="0")
```

`class AuditLog` tanımının bittiği yerden sonra yeni sınıf:
```python
class GeneratedImage(Base):
    """Gorsel uretim isi + sonucu (ComfyUI). Dosyalar DATA_DIR/images altinda."""
    __tablename__ = "generated_images"

    id = Column(String(36), primary_key=True)  # uuid4().hex
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    chat_id = Column(String(36), nullable=True)
    status = Column(String(16), nullable=False, default="queued")  # queued|running|done|error|cancelled
    preset = Column(String(16), nullable=True)      # None = auto (uretici secer)
    quality = Column(String(16), nullable=False, default="quality")
    aspect = Column(String(8), nullable=True)
    user_prompt = Column(Text, nullable=False)
    final_prompt = Column(Text, nullable=True)
    negative_prompt = Column(Text, nullable=True)
    title = Column(String(120), nullable=True)
    seed = Column(BigInteger, nullable=True)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    loras_json = Column(Text, nullable=True)
    workflow_json = Column(Text, nullable=True)
    file_path = Column(String(512), nullable=True)   # DATA_DIR'e gore posix yol
    thumb_path = Column(String(512), nullable=True)
    error = Column(Text, nullable=True)
    nsfw = Column(Boolean, nullable=False, default=False)        # istekteki izin
    skip_craft = Column(Boolean, nullable=False, default=False)  # prompt oldugu gibi
    elapsed_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)
```

`init_db` içinde, `"ALTER TABLE models ADD COLUMN tune_auto ..."` satırının bulunduğu tuple'a iki satır ekle:
```python
            "ALTER TABLE users ADD COLUMN can_generate_images BOOLEAN NOT NULL DEFAULT 0",
            "ALTER TABLE users ADD COLUMN can_nsfw_images BOOLEAN NOT NULL DEFAULT 0",
```
Aynı fonksiyonda, `UPDATE documents SET status='error' ...` try bloğunun hemen altına:
```python
        # Sunucu yeniden basladiginda yarim kalan gorsel isleri takili kalmasin.
        try:
            await conn.execute(text(
                "UPDATE generated_images SET status='error', error='Sunucu yeniden başladı' "
                "WHERE status IN ('queued','running')"
            ))
        except Exception:
            pass  # tablo henuz yoksa sorun degil
```

- [ ] **Step 4: Migration yaz** — `alembic/versions/d1e2f3a4b5c6_add_image_generation.py`:
```python
"""add image generation (generated_images + user image flags)

Revision ID: d1e2f3a4b5c6
Revises: c4873443e05f
Create Date: 2026-10-01
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d1e2f3a4b5c6"
down_revision: Union[str, None] = "c4873443e05f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as b:
        b.add_column(sa.Column("can_generate_images", sa.Boolean(), nullable=False, server_default="0"))
        b.add_column(sa.Column("can_nsfw_images", sa.Boolean(), nullable=False, server_default="0"))
    op.create_table(
        "generated_images",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="queued"),
        sa.Column("preset", sa.String(length=16), nullable=True),
        sa.Column("quality", sa.String(length=16), nullable=False, server_default="quality"),
        sa.Column("aspect", sa.String(length=8), nullable=True),
        sa.Column("user_prompt", sa.Text(), nullable=False),
        sa.Column("final_prompt", sa.Text(), nullable=True),
        sa.Column("negative_prompt", sa.Text(), nullable=True),
        sa.Column("title", sa.String(length=120), nullable=True),
        sa.Column("seed", sa.BigInteger(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("loras_json", sa.Text(), nullable=True),
        sa.Column("workflow_json", sa.Text(), nullable=True),
        sa.Column("file_path", sa.String(length=512), nullable=True),
        sa.Column("thumb_path", sa.String(length=512), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("nsfw", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("skip_craft", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("elapsed_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("generated_images", schema=None) as b:
        b.create_index(b.f("ix_generated_images_user_id"), ["user_id"], unique=False)
        b.create_index(b.f("ix_generated_images_created_at"), ["created_at"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("generated_images", schema=None) as b:
        b.drop_index(b.f("ix_generated_images_created_at"))
        b.drop_index(b.f("ix_generated_images_user_id"))
    op.drop_table("generated_images")
    with op.batch_alter_table("users", schema=None) as b:
        b.drop_column("can_nsfw_images")
        b.drop_column("can_generate_images")
```

- [ ] **Step 5: `server/services/image_perms.py` yaz**
```python
"""Gorsel uretim yetkileri. Admin her zaman yetkilidir."""


def can_generate(user) -> bool:
    return getattr(user, "role", None) == "admin" or bool(getattr(user, "can_generate_images", False))


def can_nsfw(user) -> bool:
    return getattr(user, "role", None) == "admin" or bool(getattr(user, "can_nsfw_images", False))
```

- [ ] **Step 6: Testleri çalıştır + migration'ı kopya DB'de dene**

Run: `.venv/Scripts/python.exe -m pytest tests/test_image_db.py -v`
Expected: 3 passed

Run (gerçek DB'nin KOPYASI üzerinde, asıl `data/chat.db`'ye dokunmadan):
```bash
cp data/chat.db "$TMP/chat_copy.db" && .venv/Scripts/python.exe -c "
from alembic.config import Config; from alembic import command; import os
c=Config('alembic.ini'); c.set_main_option('sqlalchemy.url','sqlite:///'+os.environ['TMP'].replace('\\\\','/')+'/chat_copy.db'); command.upgrade(c,'head'); print('OK')"
```
Expected: `OK` (hata yok). (Kopya DB alembic damgasız ise "table already exists" görürsen bu, uygulamanın `stamp` yolunu kullandığı anlamına gelir; o durumda additive ALTER fallback'i kolonları ekler — sorun değil, not düş.)

---

### Task 6: `model_gate.image()` — VRAM kilidi

**Files:**
- Modify: `server/services/model_gate.py` (`internal` fonksiyonundan sonra, `stats`'tan önce)
- Test: `tests/test_model_gate_image.py`

**Interfaces:**
- Consumes: mevcut `_lock`, `_evict_other_big`, `_api_active`
- Produces: `model_gate.image()` — async context manager; ortak `_lock`'u alır, API'de aktif olmayan TÜM büyük Ollama modellerini boşaltır. `SEQUENTIAL_MODEL_LOADING` kapalı olsa bile çalışır.

- [ ] **Step 1: Failing test yaz** — `tests/test_model_gate_image.py`:
```python
from server import config
from server.services import model_gate


async def test_image_evicts_all_big_models_and_holds_lock(monkeypatch):
    unloaded = []
    loaded = ["qwen3.6:35b", "bge-m3:latest"]

    async def fake_loaded(client):
        return [n for n in loaded if n not in unloaded]

    async def fake_size(client, name):
        return 22e9 if name.startswith("qwen") else 1e9

    async def fake_unload(client, name):
        unloaded.append(name)

    monkeypatch.setattr(model_gate, "_loaded_models", fake_loaded)
    monkeypatch.setattr(model_gate, "_model_size", fake_size)
    monkeypatch.setattr(model_gate, "_unload", fake_unload)
    monkeypatch.setattr(config, "SEQUENTIAL_MODEL_LOADING", False)

    async with model_gate.image():
        assert model_gate.stats()["busy"] is True
    assert unloaded == ["qwen3.6:35b"]
    assert model_gate.stats()["busy"] is False


async def test_image_spares_models_in_active_api_use(monkeypatch):
    unloaded = []

    async def fake_loaded(client):
        return ["qwen3.6:35b"]

    async def fake_size(client, name):
        return 22e9

    async def fake_unload(client, name):
        unloaded.append(name)

    monkeypatch.setattr(model_gate, "_loaded_models", fake_loaded)
    monkeypatch.setattr(model_gate, "_model_size", fake_size)
    monkeypatch.setattr(model_gate, "_unload", fake_unload)
    async with model_gate.api_use("qwen3.6:35b"):
        async with model_gate.image():
            pass
    assert unloaded == []
```

- [ ] **Step 2: Çalıştır, başarısız olduğunu gör**

Run: `.venv/Scripts/python.exe -m pytest tests/test_model_gate_image.py -v`
Expected: FAIL — `AttributeError: module ... has no attribute 'image'`

- [ ] **Step 3: Uygula** — `model_gate.py` içinde `def stats()` satırından hemen önce:
```python
@asynccontextmanager
async def image():
    """ComfyUI gorsel isi: ortak buyuk model kilidini alir ve API'de aktif
    olmayan TUM buyuk Ollama modellerini bosaltir (VRAM ComfyUI'a kalir).
    SEQUENTIAL_MODEL_LOADING kapali olsa bile uygulanir: 16 GB'ta ikisi sigmaz."""
    async with _lock:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                await _evict_other_big(client, "", None)
        except Exception:
            log.warning("Gorsel isi oncesi model bosaltma basarisiz", exc_info=True)
        yield
```
Not: `_evict_other_big` içindeki `spare` kümesi `{""}` olur; hiçbir gerçek model adı korunmaz (istenen davranış). Testlerde `_unload` sonrası `/api/ps` bekleme döngüsü `fake_loaded` sayesinde hemen biter.

- [ ] **Step 4: Testleri çalıştır**

Run: `.venv/Scripts/python.exe -m pytest tests/test_model_gate_image.py -v`
Expected: 2 passed

---

### Task 7: Görsel deposu + pipeline

**Files:**
- Create: `server/services/image_store.py`, `server/services/image_pipeline.py`
- Test: `tests/test_image_store.py`, `tests/test_image_pipeline.py`

**Interfaces:**
- Consumes: Task 1–6'daki her şey (`is_blocked`, `PRESETS`, `LoraRef`, `build`, `ComfyClient`, `ComfyError`, `ComfyOOM`, `prompt_crafter.craft/fallback`, `model_gate.image`)
- Produces:
  - `image_store.THUMB_EDGE = 384`; `save(user_id: int, job_id: str, png: bytes) -> tuple[str, str, int, int]` (png_rel, thumb_rel, width, height); `resolve(rel: str) -> Path` (IMAGES_DIR dışıysa `ValueError`); `delete(*rels: str | None) -> None`
  - `image_pipeline.Blocked(Exception)`; `JobSpec(request, preset="auto", quality="quality", aspect=None, seed=None, loras=[], allow_nsfw=False, skip_craft=False, negative=None)`; `JobResult(preset, quality, title, final_prompt, negative, seed, width, height, workflow, png)`; `attempt_plan(quality) -> list[str]`; `async run(spec, *, comfy, on_stage=..., should_free=..., crafter=None, gate=None) -> JobResult`

- [ ] **Step 1: Failing testler yaz**

`tests/test_image_store.py`:
```python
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
```

`tests/test_image_pipeline.py`:
```python
from contextlib import asynccontextmanager

import pytest

from server.services import image_pipeline as ip
from server.services.comfy_client import ComfyError, ComfyOOM
from server.services.prompt_crafter import CraftResult


class FakeComfy:
    def __init__(self, failures=(), healthy=True):
        self.failures = list(failures)   # her submit/wait denemesi icin istisna ya da None
        self.healthy = healthy
        self.built_qualities = []
        self.freed = 0
        self.interrupted = 0

    async def health(self):
        return self.healthy

    async def submit(self, wf, cid):
        self.built_qualities.append(sum(1 for n in wf.values() if n["class_type"] == "KSampler"))
        return "p"

    async def wait(self, pid, cid, timeout_s, on_progress=None):
        exc = self.failures.pop(0) if self.failures else None
        if exc:
            raise exc
        if on_progress:
            on_progress(5, 10, "3")
        return [{"filename": "x.png", "subfolder": "", "type": "output"}]

    async def fetch_image(self, ref):
        return b"PNG"

    async def free(self):
        self.freed += 1

    async def interrupt(self):
        self.interrupted += 1


@asynccontextmanager
async def no_gate():
    yield


def crafter_returning(**kw):
    calls = []

    async def crafter(request, preset, aspect, allow_nsfw):
        calls.append(request)
        base = dict(preset="chroma", prompt="a cat", negative="", aspect="1:1", title="Kedi")
        base.update(kw)
        return CraftResult(**base)

    crafter.calls = calls
    return crafter


async def run(spec, comfy, crafter=None, **kw):
    return await ip.run(spec, comfy=comfy, crafter=crafter or crafter_returning(),
                        gate=no_gate, **kw)


def test_attempt_plan():
    assert ip.attempt_plan("max") == ["max", "max", "quality"]
    assert ip.attempt_plan("fast") == ["fast", "fast"]


async def test_guard_blocks_before_crafting():
    crafter = crafter_returning()
    with pytest.raises(ip.Blocked):
        await run(ip.JobSpec(request="nude 15 year old"), FakeComfy(), crafter)
    assert crafter.calls == []


async def test_crafter_blocked_flag_blocks():
    with pytest.raises(ip.Blocked):
        await run(ip.JobSpec(request="x"), FakeComfy(), crafter_returning(blocked=True))


async def test_success_keeps_seed_reports_stages_and_frees():
    stages = []
    comfy = FakeComfy()
    res = await run(ip.JobSpec(request="kedi", seed=123), comfy,
                    on_stage=lambda s, p: stages.append((s, p)))
    assert (res.png, res.seed, res.preset, res.quality, res.title) == (b"PNG", 123, "chroma", "quality", "Kedi")
    assert (res.width, res.height) == (1024, 1024)
    assert ("rendering", 0.5) in stages and stages[0] == ("prompt", None)
    assert comfy.freed == 1


async def test_oom_retries_same_then_lower_quality():
    comfy = FakeComfy(failures=[ComfyOOM("oom"), ComfyOOM("oom"), None])
    res = await run(ip.JobSpec(request="kedi", quality="quality"), comfy)
    assert res.quality == "fast"
    assert comfy.built_qualities == [2, 2, 1]   # quality, quality, fast (KSampler sayisi)
    assert comfy.freed == 3                     # 2 OOM + son


async def test_oom_everywhere_raises():
    comfy = FakeComfy(failures=[ComfyOOM("a"), ComfyOOM("b")])
    with pytest.raises(ComfyError, match="VRAM"):
        await run(ip.JobSpec(request="kedi", quality="fast"), comfy)


async def test_timeout_interrupts():
    comfy = FakeComfy(failures=[TimeoutError()])
    with pytest.raises(ComfyError, match="Zaman"):
        await run(ip.JobSpec(request="kedi"), comfy)
    assert comfy.interrupted == 1


async def test_offline_comfy_raises():
    with pytest.raises(ComfyError, match="çalışmıyor"):
        await run(ip.JobSpec(request="kedi"), FakeComfy(healthy=False))


async def test_should_free_false_skips_free():
    comfy = FakeComfy()
    await run(ip.JobSpec(request="kedi"), comfy, should_free=lambda: False)
    assert comfy.freed == 0


async def test_skip_craft_uses_raw_prompt_and_negative():
    crafter = crafter_returning()
    res = await run(ip.JobSpec(request="exact prompt", preset="qwen", skip_craft=True,
                               allow_nsfw=True, negative="ugly"), FakeComfy(), crafter)
    assert crafter.calls == []
    assert (res.final_prompt, res.preset, res.negative) == ("exact prompt", "qwen", "ugly")
```

- [ ] **Step 2: Çalıştır, başarısız olduğunu gör**

Run: `.venv/Scripts/python.exe -m pytest tests/test_image_store.py tests/test_image_pipeline.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: `server/services/image_store.py` yaz**
```python
"""Uretilen gorsellerin diskte saklanmasi: DATA_DIR/images/<user_id>/<job_id>.png + .webp"""
import io
from pathlib import Path

from PIL import Image

from .. import config

THUMB_EDGE = 384


def _root() -> Path:
    return config.IMAGES_DIR


def save(user_id: int, job_id: str, png: bytes) -> tuple[str, str, int, int]:
    d = _root() / str(int(user_id))
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{job_id}.png"
    p.write_bytes(png)
    tp = d / f"{job_id}.webp"
    with Image.open(io.BytesIO(png)) as im:
        w, h = im.size
        thumb = im.convert("RGB")
        thumb.thumbnail((THUMB_EDGE, THUMB_EDGE))
        thumb.save(tp, "WEBP", quality=82)
    return (p.relative_to(config.DATA_DIR).as_posix(),
            tp.relative_to(config.DATA_DIR).as_posix(), w, h)


def resolve(rel: str) -> Path:
    p = (config.DATA_DIR / rel).resolve()
    if not p.is_relative_to(_root().resolve()):
        raise ValueError("gecersiz gorsel yolu")
    return p


def delete(*rels: str | None) -> None:
    for rel in rels:
        if not rel:
            continue
        try:
            resolve(rel).unlink(missing_ok=True)
        except ValueError:
            pass
```

- [ ] **Step 4: `server/services/image_pipeline.py` yaz**
```python
"""Tek gorsel isinin uctan uca akisi:
guard -> prompt uretici -> guard -> model_gate.image() -> ComfyUI (OOM'da ayni
kalitede bir kez daha, sonra bir alt kalite) -> (kuyruk bossa) /free."""
import asyncio
import logging
import random
import uuid
from dataclasses import dataclass, field
from typing import Callable

from . import image_guard, model_gate, prompt_crafter, workflow_builder
from .comfy_client import ComfyClient, ComfyError, ComfyOOM
from .image_presets import PRESETS, QUALITIES, LoraRef

log = logging.getLogger(__name__)


class Blocked(Exception):
    pass


@dataclass
class JobSpec:
    request: str
    preset: str = "auto"
    quality: str = "quality"
    aspect: str | None = None
    seed: int | None = None
    loras: list[LoraRef] = field(default_factory=list)
    allow_nsfw: bool = False
    skip_craft: bool = False
    negative: str | None = None


@dataclass
class JobResult:
    preset: str
    quality: str
    title: str
    final_prompt: str
    negative: str
    seed: int
    width: int
    height: int
    workflow: dict
    png: bytes


def attempt_plan(quality: str) -> list[str]:
    idx = QUALITIES.index(quality)
    plan = [quality, quality]
    if idx > 0:
        plan.append(QUALITIES[idx - 1])
    return plan


StageFn = Callable[[str, float | None], None]


async def run(spec: JobSpec, *, comfy: ComfyClient, on_stage: StageFn = lambda s, p: None,
              should_free: Callable[[], bool] = lambda: True,
              crafter=None, gate=None) -> JobResult:
    crafter = crafter or prompt_crafter.craft
    gate = gate or model_gate.image
    if image_guard.is_blocked(spec.request):
        raise Blocked()

    on_stage("prompt", None)
    if spec.skip_craft:
        cr = prompt_crafter.fallback(spec.request, spec.preset, spec.aspect,
                                     spec.allow_nsfw, spec.negative)
    else:
        cr = await crafter(spec.request, spec.preset, spec.aspect, spec.allow_nsfw)
    if cr.blocked or image_guard.is_blocked(cr.prompt):
        raise Blocked()

    preset = PRESETS[cr.preset]
    width, height = preset.resolutions[cr.aspect]
    seed = spec.seed if spec.seed is not None else random.randint(0, 2**31 - 1)
    if not await comfy.health():
        raise ComfyError("Görsel motoru (ComfyUI) çalışmıyor")

    client_id = uuid.uuid4().hex
    on_stage("waiting_gpu", None)
    async with gate():
        try:
            last_err: Exception | None = None
            for quality in attempt_plan(spec.quality):
                wf = workflow_builder.build(preset, quality, cr.prompt, cr.negative,
                                            width, height, seed, spec.loras)
                on_stage("rendering", 0.0)
                try:
                    pid = await comfy.submit(wf, client_id)
                    refs = await comfy.wait(
                        pid, client_id, preset.timeout_s,
                        on_progress=lambda v, m, node: on_stage("rendering", v / m),
                    )
                except ComfyOOM as e:
                    last_err = e
                    log.warning("ComfyUI OOM (%s/%s): %s", preset.key, quality, e)
                    await comfy.free()
                    continue
                except TimeoutError:
                    await comfy.interrupt()
                    raise ComfyError(f"Zaman aşımı ({preset.timeout_s} sn)")
                except asyncio.CancelledError:
                    await comfy.interrupt()
                    raise
                png = await comfy.fetch_image(refs[-1])
                return JobResult(preset=preset.key, quality=quality, title=cr.title,
                                 final_prompt=cr.prompt, negative=cr.negative, seed=seed,
                                 width=width, height=height, workflow=wf, png=png)
            raise ComfyError(f"VRAM yetmedi: {last_err}")
        finally:
            if should_free():
                await comfy.free()
```

- [ ] **Step 5: Testleri çalıştır**

Run: `.venv/Scripts/python.exe -m pytest tests/test_image_store.py tests/test_image_pipeline.py -v`
Expected: 13 passed

---

### Task 8: İş kuyruğu (image_jobs) + uygulama yaşam döngüsü

**Files:**
- Create: `server/services/image_jobs.py`
- Modify: `server/main.py` (`lifespan`)
- Test: `tests/test_image_jobs.py`

**Interfaces:**
- Consumes: `GeneratedImage`, `image_pipeline.run/JobSpec/JobResult/Blocked`, `image_store.save`, `ComfyClient`, `ComfyError`, `auth_v2.audit(action, user_id=..., detail=...)`
- Produces:
  - `async start() -> None`, `async stop() -> None`
  - `async enqueue(*, user_id: int, request: str, preset: str = "auto", quality: str = "quality", aspect: str | None = None, seed: int | None = None, loras: list[LoraRef] | None = None, allow_nsfw: bool = False, skip_craft: bool = False, negative: str | None = None, chat_id: str | None = None) -> str` (job_id)
  - `progress(job_id: str) -> dict | None` (`{"stage": str, "progress": float | None}`)
  - `async cancel(job_id: str) -> bool`
  - Test kancaları: modül değişkenleri `run_pipeline`, `comfy_factory`; `_reset_for_tests()`

- [ ] **Step 1: Failing test yaz** — `tests/test_image_jobs.py`:
```python
import asyncio
import io

import pytest
from PIL import Image
from sqlalchemy import select

from server import database
from server.database import AuditLog, GeneratedImage, User
from server.services import image_jobs, image_pipeline


def png():
    buf = io.BytesIO()
    Image.new("RGB", (64, 64)).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
async def user_id():
    async with database.async_session_maker() as s:
        u = User(username="mehmet", pass_hash="x")
        s.add(u)
        await s.commit()
        return u.id


@pytest.fixture(autouse=True)
async def _jobs(monkeypatch):
    image_jobs._reset_for_tests()
    monkeypatch.setattr(image_jobs, "comfy_factory", lambda: object())
    yield
    await image_jobs.stop()
    image_jobs._reset_for_tests()


async def wait_status(job_id, statuses=("done", "error", "cancelled"), timeout=3.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        async with database.async_session_maker() as s:
            row = await s.get(GeneratedImage, job_id)
            if row.status in statuses:
                return row
        await asyncio.sleep(0.02)
    raise AssertionError("is bitmedi")


async def test_success_saves_file_and_metadata(monkeypatch, user_id):
    async def fake_run(spec, *, comfy, on_stage, should_free):
        on_stage("rendering", 0.5)
        return image_pipeline.JobResult(preset="zimage", quality=spec.quality, title="Kedi",
                                        final_prompt="a cat", negative="", seed=9,
                                        width=64, height=64, workflow={"1": {}}, png=png())

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="kedi", quality="fast")
    row = await wait_status(jid)
    assert (row.status, row.preset, row.seed, row.title, row.final_prompt) == ("done", "zimage", 9, "Kedi", "a cat")
    assert row.file_path.endswith(".png") and row.thumb_path.endswith(".webp")
    assert row.elapsed_ms is not None and image_jobs.progress(jid) is None


async def test_blocked_marks_error_and_audits(monkeypatch, user_id):
    async def fake_run(spec, **kw):
        raise image_pipeline.Blocked()

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    row = await wait_status(jid)
    assert row.status == "error" and "engellendi" in row.error
    async with database.async_session_maker() as s:
        actions = (await s.execute(select(AuditLog.action))).scalars().all()
    assert "image_blocked" in actions


async def test_cancel_queued_job_without_worker(user_id):
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    assert await image_jobs.cancel(jid) is True
    row = await wait_status(jid)
    assert row.status == "cancelled"


async def test_cancel_running_job(monkeypatch, user_id):
    started = asyncio.Event()

    async def slow_run(spec, **kw):
        started.set()
        await asyncio.sleep(10)

    monkeypatch.setattr(image_jobs, "run_pipeline", slow_run)
    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    await asyncio.wait_for(started.wait(), 2)
    assert await image_jobs.cancel(jid) is True
    row = await wait_status(jid)
    assert row.status == "cancelled"


async def test_spec_is_rebuilt_from_row(monkeypatch, user_id):
    seen = {}

    async def fake_run(spec, **kw):
        seen["spec"] = spec
        raise image_pipeline.ComfyError("offline")

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    await image_jobs.start()
    from server.services.image_presets import LoraRef
    jid = await image_jobs.enqueue(user_id=user_id, request="r", preset="qwen", quality="max",
                                   aspect="16:9", seed=5, loras=[LoraRef("a.safetensors", 0.5)],
                                   allow_nsfw=True, skip_craft=True, negative="ugly")
    row = await wait_status(jid)
    s = seen["spec"]
    assert (s.preset, s.quality, s.aspect, s.seed, s.allow_nsfw, s.skip_craft, s.negative) == \
        ("qwen", "max", "16:9", 5, True, True, "ugly")
    assert s.loras == [LoraRef("a.safetensors", 0.5)]
    assert row.status == "error" and row.error == "offline"
```

- [ ] **Step 2: Çalıştır, başarısız olduğunu gör**

Run: `.venv/Scripts/python.exe -m pytest tests/test_image_jobs.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Uygula** — `server/services/image_jobs.py`:
```python
"""Gorsel uretim kuyrugu: tek worker (tek GPU), isler DB'de kayitli.

Ilerleme (asama + yuzde) bellekte tutulur; kalici durum generated_images
tablosundadir. Sunucu yeniden baslarsa yarim isler init_db'de 'error' olur.
"""
import asyncio
import json
import logging
import time
import uuid
from dataclasses import asdict
from datetime import datetime, timezone

from .. import database
from ..database import GeneratedImage
from . import image_pipeline, image_store
from .comfy_client import ComfyClient, ComfyError
from .image_presets import LoraRef

log = logging.getLogger(__name__)

# Testlerde degistirilir
run_pipeline = image_pipeline.run
comfy_factory = ComfyClient

_queue: asyncio.Queue | None = None
_progress: dict[str, dict] = {}
_running: dict[str, asyncio.Task] = {}
_worker: asyncio.Task | None = None


def _q() -> asyncio.Queue:
    global _queue
    if _queue is None:
        _queue = asyncio.Queue()
    return _queue


def _reset_for_tests() -> None:
    global _queue, _worker
    _queue, _worker = None, None
    _progress.clear()
    _running.clear()


async def start() -> None:
    global _worker
    if _worker is None or _worker.done():
        _worker = asyncio.create_task(_worker_loop(), name="image-jobs-worker")


async def stop() -> None:
    global _worker
    for task in list(_running.values()):
        task.cancel()
    if _worker is not None:
        _worker.cancel()
        try:
            await _worker
        except BaseException:  # noqa: BLE001
            pass
        _worker = None


async def enqueue(*, user_id: int, request: str, preset: str = "auto", quality: str = "quality",
                  aspect: str | None = None, seed: int | None = None,
                  loras: list[LoraRef] | None = None, allow_nsfw: bool = False,
                  skip_craft: bool = False, negative: str | None = None,
                  chat_id: str | None = None) -> str:
    job_id = uuid.uuid4().hex
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(
            id=job_id, user_id=user_id, chat_id=chat_id, status="queued",
            preset=None if preset == "auto" else preset, quality=quality, aspect=aspect,
            user_prompt=request, seed=seed, negative_prompt=negative,
            loras_json=json.dumps([asdict(x) for x in (loras or [])]),
            nsfw=allow_nsfw, skip_craft=skip_craft,
        ))
        await s.commit()
    _progress[job_id] = {"stage": "queued", "progress": None}
    await _q().put(job_id)
    return job_id


def progress(job_id: str) -> dict | None:
    return _progress.get(job_id)


async def cancel(job_id: str) -> bool:
    task = _running.get(job_id)
    if task is not None:
        task.cancel()
        return True
    async with database.async_session_maker() as s:
        row = await s.get(GeneratedImage, job_id)
        if row is None or row.status != "queued":
            return False
        row.status, row.error = "cancelled", "İptal edildi"
        row.finished_at = datetime.now(timezone.utc)
        await s.commit()
    _progress.pop(job_id, None)
    return True


async def _worker_loop() -> None:
    while True:
        job_id = await _q().get()
        task = asyncio.create_task(_process(job_id))
        _running[job_id] = task
        try:
            await asyncio.wait({task})
        finally:
            _running.pop(job_id, None)
            _q().task_done()


async def _process(job_id: str) -> None:
    async with database.async_session_maker() as s:
        row = await s.get(GeneratedImage, job_id)
        if row is None or row.status != "queued":
            _progress.pop(job_id, None)
            return
        row.status = "running"
        await s.commit()
        spec = image_pipeline.JobSpec(
            request=row.user_prompt, preset=row.preset or "auto", quality=row.quality,
            aspect=row.aspect, seed=row.seed,
            loras=[LoraRef(**x) for x in json.loads(row.loras_json or "[]")],
            allow_nsfw=bool(row.nsfw), skip_craft=bool(row.skip_craft),
            negative=row.negative_prompt,
        )
        user_id = row.user_id

    def on_stage(stage: str, p: float | None) -> None:
        _progress[job_id] = {"stage": stage, "progress": p}

    t0 = time.monotonic()
    status, error, result, paths = "error", None, None, None
    try:
        result = await run_pipeline(spec, comfy=comfy_factory(), on_stage=on_stage,
                                    should_free=lambda: _q().empty())
        paths = image_store.save(user_id, job_id, result.png)
        status = "done"
    except image_pipeline.Blocked:
        error = "Bu istek engellendi (reşit olmayanları içeren cinsel içerik)."
        from ..auth_v2 import audit
        await audit("image_blocked", user_id=user_id, detail=spec.request[:300])
    except asyncio.CancelledError:
        status, error = "cancelled", "İptal edildi"
    except ComfyError as e:
        error = str(e)
    except Exception as e:  # noqa: BLE001
        log.exception("Gorsel isi basarisiz: %s", job_id)
        error = f"Beklenmeyen hata: {e}"

    async with database.async_session_maker() as s:
        row = await s.get(GeneratedImage, job_id)
        row.status, row.error = status, error
        row.elapsed_ms = int((time.monotonic() - t0) * 1000)
        row.finished_at = datetime.now(timezone.utc)
        if result is not None:
            row.preset, row.quality, row.title = result.preset, result.quality, result.title
            row.final_prompt, row.negative_prompt = result.final_prompt, result.negative
            row.seed = result.seed
            row.workflow_json = json.dumps(result.workflow)
        if paths is not None:
            row.file_path, row.thumb_path, row.width, row.height = paths
        await s.commit()
    _progress.pop(job_id, None)
```

- [ ] **Step 4: `server/main.py` lifespan'ını güncelle**

Mevcut:
```python
@asynccontextmanager
async def lifespan(app):
    settings.init()
    await init_db()
    yield
```
Yeni:
```python
@asynccontextmanager
async def lifespan(app):
    settings.init()
    await init_db()
    from .services import image_jobs
    await image_jobs.start()
    try:
        yield
    finally:
        await image_jobs.stop()
```

- [ ] **Step 5: Testleri çalıştır**

Run: `.venv/Scripts/python.exe -m pytest tests/test_image_jobs.py -v`
Expected: 5 passed

---

### Task 9: HTTP API (images router) + `/me` + admin bayrakları

**Files:**
- Create: `server/routers/images.py`
- Modify: `server/main.py` (router kaydı), `server/routers/auth.py` (`/me`), `server/routers/admin.py` (kullanıcı listesi + yeni PATCH)
- Test: `tests/test_images_router.py`

**Interfaces:**
- Consumes: `image_jobs.enqueue/progress/cancel`, `image_perms`, `PRESETS`, `QUALITIES`, `build`, `validate`, `ComfyClient`, `image_store.resolve/delete`, `auth_v2.current_user/require_admin`
- Produces (HTTP, hepsi Bearer):
  - `GET /api/v2/images/presets` → `{comfy_online, allow_nsfw, presets:[{key,label,description,aspects,supports_negative,available_qualities,missing}], loras:[str]}`
  - `POST /api/v2/images/jobs` body `JobIn` → `{job_id}`
  - `GET /api/v2/images/jobs/{id}` → `job_dict + {stage, progress}`
  - `POST /api/v2/images/jobs/{id}/cancel` → `{cancelled}`
  - `GET /api/v2/images?limit=&offset=` → `{images:[job_dict]}` (yalnız `done`)
  - `GET /api/v2/images/{id}/file?thumb=1` → PNG/WebP
  - `DELETE /api/v2/images/{id}` → `{deleted: true}`
  - `PATCH /api/v2/admin/users/{id}/image-perms` body `{can_generate_images?, can_nsfw_images?}`
  - `/api/v2/auth/me` yanıtına `can_generate_images`, `can_nsfw_images` (etkin değerler)
  - Python: `images.get_comfy()` (override edilebilir bağımlılık), `images.job_dict(row) -> dict`

- [ ] **Step 1: Failing test yaz** — `tests/test_images_router.py`:
```python
import httpx
import pytest

from server import database
from server.auth_v2 import current_user
from server.database import GeneratedImage, User
from server.main import app
from server.routers import images as images_router
from server.services import image_jobs


class OfflineComfy:
    async def health(self):
        return False


async def make_user(name, role="user", gen=False, nsfw=False):
    async with database.async_session_maker() as s:
        u = User(username=name, pass_hash="x", role=role, can_generate_images=gen, can_nsfw_images=nsfw)
        s.add(u)
        await s.commit()
        return u


@pytest.fixture
def client_as():
    def _as(user):
        app.dependency_overrides[current_user] = lambda: user
        app.dependency_overrides[images_router.get_comfy] = lambda: OfflineComfy()
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    yield _as
    app.dependency_overrides.clear()


async def test_user_without_flag_gets_403(client_as):
    u = await make_user("nogen")
    async with client_as(u) as c:
        assert (await c.get("/api/v2/images/presets")).status_code == 403
        assert (await c.post("/api/v2/images/jobs", json={"request": "x"})).status_code == 403


async def test_presets_offline(client_as):
    u = await make_user("gen", gen=True)
    async with client_as(u) as c:
        r = await c.get("/api/v2/images/presets")
    body = r.json()
    assert r.status_code == 200 and body["comfy_online"] is False and body["allow_nsfw"] is False
    assert {p["key"] for p in body["presets"]} == {"chroma", "zimage", "qwen"}
    assert all(p["available_qualities"] == [] for p in body["presets"])


async def test_create_job_passes_effective_nsfw(client_as, monkeypatch):
    seen = {}

    async def fake_enqueue(**kw):
        seen.update(kw)
        return "j1"

    monkeypatch.setattr(image_jobs, "enqueue", fake_enqueue)
    u = await make_user("gen2", gen=True, nsfw=False)
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/jobs", json={
            "request": "kedi", "preset": "chroma", "quality": "max", "aspect": "3:4",
            "loras": [{"name": "a.safetensors", "strength": 0.7}]})
    assert r.json() == {"job_id": "j1"}
    assert seen["allow_nsfw"] is False and seen["user_id"] == u.id
    assert seen["preset"] == "chroma" and seen["loras"][0].name == "a.safetensors"


async def test_invalid_body_rejected(client_as):
    u = await make_user("gen3", gen=True)
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/jobs", json={"request": "x", "preset": "dalle"})
        assert r.status_code == 422
        r = await c.post("/api/v2/images/jobs", json={"request": "x", "loras": [{"name": "a"}] * 4})
        assert r.status_code == 422


async def test_job_of_other_user_is_404_but_admin_sees_it(client_as):
    owner = await make_user("owner", gen=True)
    other = await make_user("other", gen=True)
    admin = await make_user("boss", role="admin")
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(id="c" * 32, user_id=owner.id, user_prompt="x", status="done"))
        await s.commit()
    async with client_as(other) as c:
        assert (await c.get(f"/api/v2/images/jobs/{'c' * 32}")).status_code == 404
    async with client_as(admin) as c:
        r = await c.get(f"/api/v2/images/jobs/{'c' * 32}")
        assert r.status_code == 200 and r.json()["status"] == "done"


async def test_gallery_lists_only_own_done_images(client_as):
    u = await make_user("gal", gen=True)
    async with database.async_session_maker() as s:
        s.add(GeneratedImage(id="d" * 32, user_id=u.id, user_prompt="a", status="done"))
        s.add(GeneratedImage(id="e" * 32, user_id=u.id, user_prompt="b", status="error"))
        await s.commit()
    async with client_as(u) as c:
        ids = [x["id"] for x in (await c.get("/api/v2/images")).json()["images"]]
    assert ids == ["d" * 32]


async def test_admin_sets_image_perms_and_me_reports(client_as):
    admin = await make_user("root", role="admin")
    target = await make_user("hedef")
    async with client_as(admin) as c:
        r = await c.patch(f"/api/v2/admin/users/{target.id}/image-perms",
                          json={"can_generate_images": True})
        assert r.status_code == 200 and r.json()["can_generate_images"] is True
        me = (await c.get("/api/v2/auth/me")).json()
        assert me["can_generate_images"] is True and me["can_nsfw_images"] is True
```

- [ ] **Step 2: Çalıştır, başarısız olduğunu gör**

Run: `.venv/Scripts/python.exe -m pytest tests/test_images_router.py -v`
Expected: FAIL — `ImportError: cannot import name 'images' from 'server.routers'`

- [ ] **Step 3: `server/routers/images.py` yaz**
```python
"""Gorsel uretim API'si (ComfyUI). Yetki: admin veya can_generate_images."""
import json
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config
from ..auth_v2 import current_user
from ..database import GeneratedImage, User, get_session
from ..services import image_jobs, image_store
from ..services.comfy_client import ComfyClient
from ..services.image_perms import can_generate, can_nsfw
from ..services.image_presets import PRESETS, QUALITIES, LoraRef
from ..services.workflow_builder import build, validate

router = APIRouter(prefix="/api/v2/images", tags=["images"])

PresetIn = Literal["auto", "chroma", "zimage", "qwen"]
QualityIn = Literal["fast", "quality", "max"]
AspectIn = Literal["1:1", "3:4", "4:3", "16:9", "9:16"]


class LoraIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    strength: float = Field(1.0, ge=-2.0, le=2.0)


class JobIn(BaseModel):
    request: str = Field(min_length=1, max_length=4000)
    preset: PresetIn = "auto"
    quality: QualityIn = "quality"
    aspect: AspectIn | None = None
    seed: int | None = Field(None, ge=0, le=2**32 - 1)
    loras: list[LoraIn] = Field(default_factory=list, max_length=3)
    skip_craft: bool = False
    negative: str | None = Field(None, max_length=2000)
    chat_id: str | None = Field(None, max_length=36)


def get_comfy() -> ComfyClient:
    return ComfyClient()


async def require_image_user(user: User = Depends(current_user)) -> User:
    if not config.IMAGE_GEN_ENABLED:
        raise HTTPException(status_code=503, detail="Görsel üretim kapalı")
    if not can_generate(user):
        raise HTTPException(status_code=403, detail="Görsel üretim yetkiniz yok")
    return user


def _iso(dt):
    return dt.isoformat() if dt else None


def job_dict(row: GeneratedImage) -> dict:
    return {
        "id": row.id, "status": row.status, "preset": row.preset, "quality": row.quality,
        "aspect": row.aspect, "title": row.title, "user_prompt": row.user_prompt,
        "final_prompt": row.final_prompt, "negative_prompt": row.negative_prompt,
        "seed": row.seed, "width": row.width, "height": row.height,
        "loras": json.loads(row.loras_json or "[]"), "error": row.error,
        "elapsed_ms": row.elapsed_ms, "created_at": _iso(row.created_at),
        "finished_at": _iso(row.finished_at), "chat_id": row.chat_id,
    }


async def _own_row(image_id: str, user: User, db: AsyncSession) -> GeneratedImage:
    row = await db.get(GeneratedImage, image_id)
    if row is None or (row.user_id != user.id and user.role != "admin"):
        raise HTTPException(status_code=404, detail="Görsel bulunamadı")
    return row


_info_cache: dict = {"at": 0.0, "data": None}


async def _object_info(comfy: ComfyClient) -> dict | None:
    if _info_cache["data"] is not None and time.monotonic() - _info_cache["at"] < 60:
        return _info_cache["data"]
    try:
        data = await comfy.object_info()
    except Exception:  # noqa: BLE001
        return None
    _info_cache.update(at=time.monotonic(), data=data)
    return data


@router.get("/presets")
async def presets(user: User = Depends(require_image_user),
                  comfy: ComfyClient = Depends(get_comfy)):
    online = await comfy.health()
    info = await _object_info(comfy) if online else None
    loras: list[str] = []
    if online:
        try:
            loras = await comfy.list_models("loras")
        except Exception:  # noqa: BLE001
            loras = []
    out = []
    for p in PRESETS.values():
        available, missing = [], []
        for q in QUALITIES:
            w, h = p.resolutions["1:1"]
            problems = validate(build(p, q, "x", "", w, h, 0, []), info) if info else ["ComfyUI çevrimdışı"]
            if problems:
                missing.extend(x for x in problems if x not in missing)
            else:
                available.append(q)
        out.append({"key": p.key, "label": p.label, "description": p.description,
                    "aspects": list(p.resolutions), "supports_negative": p.supports_negative,
                    "available_qualities": available, "missing": missing})
    return {"comfy_online": online, "allow_nsfw": can_nsfw(user), "presets": out, "loras": loras}


@router.post("/jobs")
async def create_job(body: JobIn, user: User = Depends(require_image_user)):
    job_id = await image_jobs.enqueue(
        user_id=user.id, request=body.request, preset=body.preset, quality=body.quality,
        aspect=body.aspect, seed=body.seed,
        loras=[LoraRef(x.name, x.strength) for x in body.loras],
        allow_nsfw=can_nsfw(user), skip_craft=body.skip_craft, negative=body.negative,
        chat_id=body.chat_id,
    )
    return {"job_id": job_id}


@router.get("/jobs/{image_id}")
async def get_job(image_id: str, user: User = Depends(require_image_user),
                  db: AsyncSession = Depends(get_session)):
    row = await _own_row(image_id, user, db)
    prog = image_jobs.progress(image_id) or {}
    return {**job_dict(row), "stage": prog.get("stage"), "progress": prog.get("progress")}


@router.post("/jobs/{image_id}/cancel")
async def cancel_job(image_id: str, user: User = Depends(require_image_user),
                     db: AsyncSession = Depends(get_session)):
    await _own_row(image_id, user, db)
    return {"cancelled": await image_jobs.cancel(image_id)}


@router.get("")
async def gallery(limit: int = 60, offset: int = 0, user: User = Depends(require_image_user),
                  db: AsyncSession = Depends(get_session)):
    limit = max(1, min(limit, 100))
    rows = (await db.execute(
        select(GeneratedImage)
        .where(GeneratedImage.user_id == user.id, GeneratedImage.status == "done")
        .order_by(GeneratedImage.created_at.desc(), GeneratedImage.id.desc())
        .limit(limit).offset(max(0, offset))
    )).scalars().all()
    return {"images": [job_dict(r) for r in rows]}


@router.get("/{image_id}/file")
async def image_file(image_id: str, thumb: bool = False, user: User = Depends(require_image_user),
                     db: AsyncSession = Depends(get_session)):
    row = await _own_row(image_id, user, db)
    rel = row.thumb_path if thumb else row.file_path
    if not rel:
        raise HTTPException(status_code=404, detail="Dosya yok")
    path = image_store.resolve(rel)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Dosya yok")
    return FileResponse(path, media_type="image/webp" if thumb else "image/png",
                        headers={"Cache-Control": "private, max-age=86400"})


@router.delete("/{image_id}")
async def delete_image(image_id: str, user: User = Depends(require_image_user),
                       db: AsyncSession = Depends(get_session)):
    row = await _own_row(image_id, user, db)
    if row.status in ("queued", "running"):
        await image_jobs.cancel(image_id)
    image_store.delete(row.file_path, row.thumb_path)
    await db.delete(row)
    await db.commit()
    return {"deleted": True}
```

- [ ] **Step 4: Router'ı kaydet** — `server/main.py`'de diğer router importlarının yanına `from .routers import images as images_router`, `app.include_router(system_router.router)` satırının altına `app.include_router(images_router.router)`.

- [ ] **Step 5: `/me` güncelle** — `server/routers/auth.py` içindeki `me()` dönüş sözlüğüne iki anahtar ekle ve dosyanın importlarına `from ..services.image_perms import can_generate, can_nsfw` ekle:
```python
        "can_generate_images": can_generate(user),
        "can_nsfw_images": can_nsfw(user),
```

- [ ] **Step 6: Admin** — `server/routers/admin.py`:
  - Kullanıcı listesindeki `out.append({...})` sözlüğüne: `"can_generate_images": bool(u.can_generate_images), "can_nsfw_images": bool(u.can_nsfw_images),`
  - `set_role` fonksiyonunun altına:
```python
class ImagePermsPatch(BaseModel):
    can_generate_images: bool | None = None
    can_nsfw_images: bool | None = None


@router.patch("/users/{user_id}/image-perms")
async def set_image_perms(
    user_id: int,
    body: ImagePermsPatch,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    result = await db.execute(select(User).where(User.id == user_id))
    target = result.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı")
    if body.can_generate_images is not None:
        target.can_generate_images = body.can_generate_images
    if body.can_nsfw_images is not None:
        target.can_nsfw_images = body.can_nsfw_images
    await db.commit()
    await audit("admin_set_image_perms", user_id=admin.id, username=admin.username,
                detail=f"{target.username}: gen={target.can_generate_images} nsfw={target.can_nsfw_images}")
    return {"username": target.username,
            "can_generate_images": bool(target.can_generate_images),
            "can_nsfw_images": bool(target.can_nsfw_images)}
```
(`BaseModel`, `select`, `audit`, `HTTPException` admin.py'de zaten import edilmiş; değilse ekle.)

- [ ] **Step 7: Testleri çalıştır**

Run: `.venv/Scripts/python.exe -m pytest tests/test_images_router.py -v`
Expected: 7 passed

---

### Task 10: Sohbet entegrasyonu (`generate_image` tool'u)

**Files:**
- Create: `server/tools/context.py`, `server/tools/image_tool.py`
- Modify: `server/tools/__init__.py` (import listesi), `server/chat.py` (tool döngüsü), `server/services/background_task.py`, `server/services/windowing.py`
- Test: `tests/test_image_tool.py`

**Interfaces:**
- Consumes: `image_jobs.enqueue`, `image_perms`, `ASPECTS`
- Produces:
  - `tools.context.tool_context: ContextVar[dict | None]` (`{"user_id": int, "chat_id": str}`)
  - Tool `generate_image(request, preset?, aspect?)` → `{"text": str, "sources": [], "images": [{"job_id", "title"}]}`
  - `run_agent_turn`'ün `tool_call` olayına `gen_images: list[dict]` alanı
  - Asistan mesajının `attachments_json`'unda `{"type": "generated_image", "job_id": str, "name": str}` öğeleri

- [ ] **Step 1: Failing test yaz** — `tests/test_image_tool.py`:
```python
from server import database
from server.database import User
from server.services import image_jobs
from server.services.windowing import _content_with_attachments
from server.tools import REGISTRY
from server.tools.context import tool_context


async def make_user(**kw):
    async with database.async_session_maker() as s:
        u = User(username=kw.pop("username", "t"), pass_hash="x", **kw)
        s.add(u)
        await s.commit()
        return u


async def test_tool_registered_with_schema():
    spec = REGISTRY["generate_image"]
    assert spec.parameters["required"] == ["request"]
    assert spec.parameters["properties"]["preset"]["enum"] == ["auto", "chroma", "zimage", "qwen"]


async def test_tool_without_context_refuses():
    tool_context.set(None)
    assert "yalnızca sohbet" in await REGISTRY["generate_image"].run({"request": "kedi"})


async def test_tool_without_permission_refuses():
    u = await make_user(username="nope")
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    assert "kapalı" in await REGISTRY["generate_image"].run({"request": "kedi"})


async def test_tool_enqueues_and_returns_image_ref(monkeypatch):
    seen = {}

    async def fake_enqueue(**kw):
        seen.update(kw)
        return "job123"

    monkeypatch.setattr(image_jobs, "enqueue", fake_enqueue)
    u = await make_user(username="ok", can_generate_images=True, can_nsfw_images=True)
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    res = await REGISTRY["generate_image"].run(
        {"request": "yağmurlu sokak", "preset": "zimage", "aspect": "bogus"})
    assert res["images"] == [{"job_id": "job123", "title": "yağmurlu sokak"}]
    assert (seen["preset"], seen["aspect"], seen["allow_nsfw"], seen["chat_id"]) == ("zimage", None, True, "c1")


def test_windowing_renders_generated_image_attachment_compactly():
    m = {"content": "İşte görsel.", "attachments": [
        {"type": "generated_image", "job_id": "j", "name": "Yağmurlu sokak"}]}
    assert _content_with_attachments(m) == "İşte görsel.\n\n[Üretilen görsel: Yağmurlu sokak]"
```

- [ ] **Step 2: Çalıştır, başarısız olduğunu gör**

Run: `.venv/Scripts/python.exe -m pytest tests/test_image_tool.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'server.tools.context'`

- [ ] **Step 3: `server/tools/context.py`**
```python
"""Arac calistirma baglami (kullanici/sohbet). background_task, run_agent_turn'u
calistirmadan once set eder; ayni asyncio gorevi icinde araclar okur."""
from contextvars import ContextVar

tool_context: ContextVar[dict | None] = ContextVar("tool_context", default=None)
```

- [ ] **Step 4: `server/tools/image_tool.py`**
```python
"""generate_image araci — istegi gorsel uretim kuyruguna alir, hemen doner.
Gorsel, asistan mesajinin altinda kart olarak (job_id ile) gosterilir."""
from .. import config, database
from ..database import User
from ..services import image_jobs
from ..services.image_perms import can_generate, can_nsfw
from ..services.image_presets import ASPECTS
from . import ToolSpec, register_tool
from .context import tool_context

_PRESETS = ["auto", "chroma", "zimage", "qwen"]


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


register_tool(ToolSpec(
    name="generate_image",
    description=(
        "Kullanıcı bir görsel/resim/fotoğraf/çizim/poster üretilmesini istediğinde kullan. "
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
```

`server/tools/__init__.py` en alttaki import listesine:
```python
from . import image_tool       # noqa: E402,F401
```

- [ ] **Step 5: `server/chat.py` tool döngüsü** — `run_agent_turn` içinde:
  - `sources: list = []` satırının hemen altına: `gen_images: list = []`
  - `sources = res.get("sources", []) or []` satırının hemen altına (aynı `if isinstance(res, dict):` bloğu içinde): `gen_images = res.get("images", []) or []`
  - Tool olayını şu hale getir:
```python
            yield {"type": "tool_call", "name": name, "arguments": args,
                   "result": text, "sources": sources, "gen_images": gen_images}
```

- [ ] **Step 6: `server/services/background_task.py`**
  - Import: `from ..database import Chat, Message, ModelCatalog, User, async_session_maker` ve `from ..tools.context import tool_context`
  - `# Uzun üretim boyunca DB transaction'ı AÇIK tutma` yorumundan ÖNCE (yani `await db.commit()`'ten önce):
```python
            # Gorsel araci yalniz yetkili kullaniciya sunulur (commit'ten ONCE oku).
            from ..services.image_perms import can_generate as _can_gen_img
            _owner = await db.get(User, c.user_id)
            _img_ok = bool(config.IMAGE_GEN_ENABLED and _owner and _can_gen_img(_owner))
```
  - `tool_payloads = ollama_tools_payload()` (else dalı) satırını değiştir:
```python
                else:
                    from ..tools import REGISTRY as _REG
                    tool_payloads = ollama_tools_payload(
                        None if _img_ok else [n for n in _REG if n != "generate_image"])
```
  - `_gen = (` satırından hemen önce: `tool_context.set({"user_id": c.user_id, "chat_id": chat_id})`
  - `tool_events: list = []` satırının altına: `turn_images: list = []`
  - `elif et == "tool_call":` dalında `tool_events.append(ev)` altına: `turn_images += ev.get("gen_images") or []`
  - `ai_msg = Message(` çağrısına yeni argüman (sources_json'ın altına):
```python
                attachments_json=(
                    json.dumps([{"type": "generated_image", "job_id": x["job_id"],
                                 "name": x.get("title") or "Görsel"} for x in turn_images],
                               ensure_ascii=False)
                    if turn_images else None
                ),
```

- [ ] **Step 7: `server/services/windowing.py`** — `_content_with_attachments` döngüsünün başına:
```python
    for a in m.get("attachments", []):
        if a.get("type") == "generated_image":
            content += f"\n\n[Üretilen görsel: {a.get('name', 'görsel')}]"
            continue
```
(mevcut `name = ...` satırları aynen kalır, sadece bu `if` eklenir.)

- [ ] **Step 8: Testleri + tüm paketi çalıştır**

Run: `.venv/Scripts/python.exe -m pytest tests -v`
Expected: tüm testler PASS (Task 1–10 toplamı)

Run: `.venv/Scripts/python.exe -c "import server.main"` → hata yok.

---

### Task 11: Frontend — API istemcisi, iş kartı, sohbet görünümü

**Files:**
- Create: `web/src/api/images.ts`, `web/src/components/images/ImageJobCard.tsx`
- Modify: `web/src/api/chats.ts` (`Attachment` tipi), `web/src/components/chat/MessageList.tsx`

**Interfaces:**
- Consumes: Task 9 HTTP uç noktaları
- Produces: `api/images.ts` export'ları (aşağıda), `ImageJobCard({ jobId, onDone? })`, `useImageObjectUrl(id: string | null, thumb?: boolean): string | null`

- [ ] **Step 1: `web/src/api/images.ts`**
```ts
import { api } from './client'

export type PresetKey = 'chroma' | 'zimage' | 'qwen'
export type Quality = 'fast' | 'quality' | 'max'
export type Aspect = '1:1' | '3:4' | '4:3' | '16:9' | '9:16'
export type JobStatus = 'queued' | 'running' | 'done' | 'error' | 'cancelled'
export interface LoraRef { name: string; strength: number }
export interface PresetInfo {
  key: PresetKey; label: string; description: string; aspects: Aspect[]
  supports_negative: boolean; available_qualities: Quality[]; missing: string[]
}
export interface PresetsResponse { comfy_online: boolean; allow_nsfw: boolean; presets: PresetInfo[]; loras: string[] }
export interface ImageJob {
  id: string; status: JobStatus; preset: PresetKey | null; quality: Quality; aspect: Aspect | null
  title: string | null; user_prompt: string; final_prompt: string | null; negative_prompt: string | null
  seed: number | null; width: number | null; height: number | null; loras: LoraRef[]
  error: string | null; elapsed_ms: number | null; created_at: string | null; finished_at: string | null
  chat_id: string | null; stage?: string | null; progress?: number | null
}
export interface JobRequest {
  request: string; preset?: PresetKey | 'auto'; quality?: Quality; aspect?: Aspect | null
  seed?: number | null; loras?: LoraRef[]; skip_craft?: boolean; negative?: string | null; chat_id?: string | null
}

export const QUALITY_LABELS: Record<Quality, string> = { fast: 'Hızlı', quality: 'Kaliteli', max: 'Maksimum' }
export const ASPECTS: Aspect[] = ['1:1', '3:4', '4:3', '16:9', '9:16']
export const STAGE_LABELS: Record<string, string> = {
  queued: 'Sırada', prompt: 'Prompt yazılıyor', waiting_gpu: 'GPU bekleniyor', rendering: 'Çiziliyor',
}
export const isTerminal = (s: JobStatus) => s === 'done' || s === 'error' || s === 'cancelled'

export const getPresets = () => api.get<PresetsResponse>('/api/v2/images/presets').then((r) => r.data)
export const createJob = (body: JobRequest) => api.post<{ job_id: string }>('/api/v2/images/jobs', body).then((r) => r.data)
export const getJob = (id: string) => api.get<ImageJob>(`/api/v2/images/jobs/${id}`).then((r) => r.data)
export const cancelJob = (id: string) => api.post<{ cancelled: boolean }>(`/api/v2/images/jobs/${id}/cancel`).then((r) => r.data)
export const listImages = (limit = 60, offset = 0) =>
  api.get<{ images: ImageJob[] }>(`/api/v2/images?limit=${limit}&offset=${offset}`).then((r) => r.data)
export const deleteImage = (id: string) => api.delete(`/api/v2/images/${id}`)
// <img> Bearer header gonderemez: dosya blob olarak cekilip object URL yapilir.
export const fetchImageBlob = (id: string, thumb = false) =>
  api.get<Blob>(`/api/v2/images/${id}/file${thumb ? '?thumb=1' : ''}`, { responseType: 'blob' }).then((r) => r.data)
```

- [ ] **Step 2: `web/src/components/images/ImageJobCard.tsx`**
```tsx
import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, X } from 'lucide-react'
import { cancelJob, fetchImageBlob, getJob, isTerminal, STAGE_LABELS, type ImageJob } from '../../api/images'

export function useImageObjectUrl(id: string | null, thumb = false): string | null {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    if (!id) { setUrl(null); return }
    let alive = true
    let made: string | null = null
    fetchImageBlob(id, thumb)
      .then((b) => { if (!alive) return; made = URL.createObjectURL(b); setUrl(made) })
      .catch(() => { if (alive) setUrl(null) })
    return () => { alive = false; if (made) URL.revokeObjectURL(made) }
  }, [id, thumb])
  return url
}

export default function ImageJobCard({ jobId, onDone }: { jobId: string; onDone?: (job: ImageJob) => void }) {
  const { data: job, isError } = useQuery({
    queryKey: ['image-job', jobId],
    queryFn: () => getJob(jobId),
    refetchInterval: (q) => (q.state.data && isTerminal(q.state.data.status) ? false : 1500),
  })
  const url = useImageObjectUrl(job?.status === 'done' ? jobId : null)

  useEffect(() => {
    if (job?.status === 'done') onDone?.(job)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job?.status])

  const box = 'w-full max-w-md overflow-hidden rounded-xl text-sm'
  const style = { background: 'var(--surface-2)', border: '1px solid var(--border)', color: 'var(--text-2)' }

  if (isError) return <div className={`${box} p-3`} style={style}>Görsel bilgisi alınamadı.</div>
  if (!job) return <div className={`${box} p-3`} style={style}>Yükleniyor…</div>

  if (job.status === 'error' || job.status === 'cancelled') {
    return (
      <div className={`${box} p-3`} style={{ ...style, color: 'var(--error)' }}>
        {job.status === 'cancelled' ? 'Görsel üretimi iptal edildi.' : `Görsel üretilemedi: ${job.error ?? ''}`}
      </div>
    )
  }

  if (job.status !== 'done') {
    const pct = job.progress != null ? Math.round(job.progress * 100) : null
    return (
      <div className={`${box} flex flex-col gap-2 p-3`} style={style}>
        <div className="flex items-center justify-between">
          <span>{STAGE_LABELS[job.stage ?? 'queued'] ?? 'Hazırlanıyor'}{pct != null ? ` · %${pct}` : '…'}</span>
          <button onClick={() => cancelJob(jobId)} title="İptal" className="rounded p-1 hover:bg-[var(--surface-3)]"><X size={14} /></button>
        </div>
        <div className="h-1.5 w-full overflow-hidden rounded-full" style={{ background: 'var(--surface-3)' }}>
          <div className="h-full transition-all" style={{ width: `${pct ?? 8}%`, background: 'var(--accent)' }} />
        </div>
        <span className="line-clamp-2 text-xs" style={{ color: 'var(--text-3)' }}>{job.user_prompt}</span>
      </div>
    )
  }

  return (
    <div className={box} style={style}>
      {url
        ? <img src={url} alt={job.title ?? ''} className="block w-full cursor-zoom-in" onClick={() => window.open(url, '_blank')} />
        : <div className="aspect-square w-full animate-pulse" style={{ background: 'var(--surface-3)' }} />}
      <div className="flex items-center justify-between gap-2 px-3 py-2 text-xs">
        <span className="truncate">{job.title || 'Görsel'} · {job.preset} · seed {job.seed}</span>
        {url && <a href={url} download={`${job.id}.png`} title="İndir" className="rounded p-1 hover:bg-[var(--surface-3)]"><Download size={14} /></a>}
      </div>
    </div>
  )
}
```

- [ ] **Step 3: `web/src/api/chats.ts`** — `Attachment` arayüzünü genişlet:
```ts
export interface Attachment { name: string; text?: string; num_images?: number; type?: string; job_id?: string }
```

- [ ] **Step 4: `MessageList.tsx`**
  - Import ekle: `import ImageJobCard from '../images/ImageJobCard'`
  - `TOOL_LABELS`'e `generate_image: 'Görsel üretimi'` ekle.
  - "Dosya ekleri" bloğunda (`{msg.attachments && msg.attachments.length > 0 && (`) yalnız normal ekleri göster: koşulu ve `map`'i `msg.attachments.filter((a) => a.type !== 'generated_image')` üzerinden yap (boşsa blok render edilmesin).
  - Asistan mesaj bloğunun kapanışından sonra, `{!isUser && showSources && msg.sources ...` satırından hemen önce:
```tsx
        {!isUser && msg.attachments?.some((a) => a.type === 'generated_image') && (
          <div className="flex w-full flex-col gap-2">
            {(msg.attachments ?? []).filter((a) => a.type === 'generated_image' && a.job_id).map((a) => (
              <ImageJobCard key={a.job_id} jobId={a.job_id!} />
            ))}
          </div>
        )}
```

- [ ] **Step 5: Derle**

Run: `cd web && npm run build`
Expected: tsc + vite hatasız biter.

---

### Task 12: Frontend — Stüdyo sayfası, menü, admin bayrakları

**Files:**
- Create: `web/src/pages/StudioPage.tsx`
- Modify: `web/src/App.tsx`, `web/src/layouts/PanelLayout.tsx`, `web/src/pages/admin/UsersTab.tsx`

**Interfaces:**
- Consumes: Task 11 export'ları, `getMe` (`web/src/api/auth.ts`), `GET /api/v2/admin/users` yanıtındaki yeni alanlar

- [ ] **Step 1: `web/src/pages/StudioPage.tsx`**
```tsx
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Plus, RefreshCw, Shuffle, Trash2, Wand2, X } from 'lucide-react'
import {
  ASPECTS, QUALITY_LABELS, createJob, deleteImage, getPresets, listImages,
  type Aspect, type ImageJob, type JobRequest, type LoraRef, type PresetKey, type Quality,
} from '../api/images'
import ImageJobCard, { useImageObjectUrl } from '../components/images/ImageJobCard'

const card = { background: 'var(--surface)', border: '1px solid var(--border)' }
const field = { background: 'var(--surface-2)', border: '1px solid var(--border)', color: 'var(--text)' }
const QUALITIES: Quality[] = ['fast', 'quality', 'max']

function Thumb({ job, onClick }: { job: ImageJob; onClick: () => void }) {
  const url = useImageObjectUrl(job.id, true)
  return (
    <button onClick={onClick} title={job.title || job.user_prompt}
      className="aspect-square overflow-hidden rounded-lg" style={{ background: 'var(--surface-2)' }}>
      {url && <img src={url} alt={job.title ?? ''} className="h-full w-full object-cover" />}
    </button>
  )
}

function Detail({ job, onClose, onRerun, onDelete }: {
  job: ImageJob; onClose: () => void; onRerun: (sameSeed: boolean) => void; onDelete: () => void
}) {
  const url = useImageObjectUrl(job.id)
  const btn = 'inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs'
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4" style={{ background: 'rgba(0,0,0,.6)' }} onClick={onClose}>
      <div className="flex max-h-full w-full max-w-5xl flex-col gap-4 overflow-auto rounded-xl p-4 lg:flex-row" style={card} onClick={(e) => e.stopPropagation()}>
        <div className="min-w-0 flex-1">
          {url && <img src={url} alt={job.title ?? ''} className="max-h-[80vh] w-full rounded-lg object-contain" />}
        </div>
        <div className="flex w-full flex-col gap-3 text-sm lg:w-80" style={{ color: 'var(--text-2)' }}>
          <div className="flex items-center justify-between">
            <strong style={{ color: 'var(--text)' }}>{job.title || 'Görsel'}</strong>
            <button onClick={onClose} title="Kapat"><X size={16} /></button>
          </div>
          <div className="text-xs">{job.preset} · {QUALITY_LABELS[job.quality]} · {job.width}×{job.height} · seed {job.seed}</div>
          <section><div className="mb-1 text-xs uppercase" style={{ color: 'var(--text-3)' }}>İstek</div><p className="whitespace-pre-wrap">{job.user_prompt}</p></section>
          {job.final_prompt && <section><div className="mb-1 text-xs uppercase" style={{ color: 'var(--text-3)' }}>Son prompt</div><p className="whitespace-pre-wrap">{job.final_prompt}</p></section>}
          {job.negative_prompt && <section><div className="mb-1 text-xs uppercase" style={{ color: 'var(--text-3)' }}>Negatif</div><p className="whitespace-pre-wrap">{job.negative_prompt}</p></section>}
          <div className="mt-auto flex flex-wrap gap-2">
            <button className={btn} style={field} onClick={() => onRerun(true)}><RefreshCw size={14} /> Tekrar üret</button>
            <button className={btn} style={field} onClick={() => onRerun(false)}><Shuffle size={14} /> Varyasyon</button>
            {url && <a className={btn} style={field} href={url} download={`${job.id}.png`}>İndir</a>}
            <button className={btn} style={{ ...field, color: 'var(--error)' }} onClick={onDelete}><Trash2 size={14} /> Sil</button>
          </div>
        </div>
      </div>
    </div>
  )
}

export default function StudioPage() {
  const qc = useQueryClient()
  const presetsQ = useQuery({ queryKey: ['image-presets'], queryFn: getPresets, refetchInterval: 30000, retry: false })
  const galleryQ = useQuery({ queryKey: ['images'], queryFn: () => listImages(), enabled: presetsQ.isSuccess })
  const [request, setRequest] = useState('')
  const [preset, setPreset] = useState<PresetKey | 'auto'>('auto')
  const [quality, setQuality] = useState<Quality>('quality')
  const [aspect, setAspect] = useState<Aspect | null>(null)
  const [seed, setSeed] = useState('')
  const [skipCraft, setSkipCraft] = useState(false)
  const [loras, setLoras] = useState<LoraRef[]>([])
  const [active, setActive] = useState<string[]>([])
  const [selected, setSelected] = useState<ImageJob | null>(null)

  const submit = useMutation({
    mutationFn: (body: JobRequest) => createJob(body),
    onSuccess: (r) => setActive((a) => [r.job_id, ...a]),
  })
  const remove = useMutation({
    mutationFn: (id: string) => deleteImage(id),
    onSuccess: () => { setSelected(null); qc.invalidateQueries({ queryKey: ['images'] }) },
  })

  if (presetsQ.isError) {
    return <div className="p-6 text-sm" style={{ color: 'var(--text-2)' }}>Görsel üretim yetkiniz yok ya da özellik kapalı. Yöneticinizden izin isteyin.</div>
  }
  const info = presetsQ.data
  const current = info?.presets.find((p) => p.key === preset)
  const qualityAllowed = (q: Quality) => !info?.comfy_online ? false : current ? current.available_qualities.includes(q) : true

  const send = () => {
    if (!request.trim()) return
    submit.mutate({
      request: request.trim(), preset, quality, aspect,
      seed: seed.trim() ? Number(seed) : null, loras, skip_craft: skipCraft,
    })
  }
  const rerun = (job: ImageJob, sameSeed: boolean) => {
    setSelected(null)
    submit.mutate({
      request: job.final_prompt || job.user_prompt, preset: job.preset ?? 'auto', quality: job.quality,
      aspect: job.aspect, seed: sameSeed ? job.seed : null, loras: job.loras,
      skip_craft: Boolean(job.final_prompt), negative: job.negative_prompt,
    })
  }
  const onDone = (job: ImageJob) => {
    setActive((a) => a.filter((id) => id !== job.id))
    qc.invalidateQueries({ queryKey: ['images'] })
  }

  return (
    <div className="grid gap-6 p-4 md:p-6 lg:grid-cols-[380px_1fr]">
      <div className="flex flex-col gap-4 self-start rounded-xl p-4" style={card}>
        <h1 className="text-lg font-semibold" style={{ color: 'var(--text)' }}>Görsel Stüdyosu</h1>
        {info && !info.comfy_online && (
          <div className="flex items-center gap-2 rounded-lg p-2 text-xs" style={{ background: 'color-mix(in srgb, var(--warning) 15%, transparent)', color: 'var(--warning)' }}>
            <AlertTriangle size={14} /> Görsel motoru (ComfyUI) çalışmıyor.
          </div>
        )}
        <textarea value={request} onChange={(e) => setRequest(e.target.value)} rows={5}
          placeholder="Ne çizilsin? (Türkçe yazabilirsin)" className="w-full rounded-lg p-2 text-sm" style={field} />
        <label className="flex items-center gap-2 text-xs" style={{ color: 'var(--text-2)' }}>
          <input type="checkbox" checked={skipCraft} onChange={(e) => setSkipCraft(e.target.checked)} />
          Promptu olduğu gibi kullan (LLM'i atla)
        </label>

        <div className="flex flex-col gap-1 text-xs" style={{ color: 'var(--text-2)' }}>
          Model
          <select value={preset} onChange={(e) => setPreset(e.target.value as PresetKey | 'auto')} className="rounded-lg p-2 text-sm" style={field}>
            <option value="auto">Otomatik (LLM seçsin)</option>
            {info?.presets.map((p) => (
              <option key={p.key} value={p.key} disabled={p.available_qualities.length === 0}
                title={p.missing.join('\n')}>{p.label}{p.available_qualities.length === 0 ? ' — kurulu değil' : ''}</option>
            ))}
          </select>
          {current && <span style={{ color: 'var(--text-3)' }}>{current.description}</span>}
        </div>

        <div className="flex flex-col gap-1 text-xs" style={{ color: 'var(--text-2)' }}>
          Kalite
          <div className="grid grid-cols-3 gap-1">
            {QUALITIES.map((q) => (
              <button key={q} disabled={!qualityAllowed(q)} onClick={() => setQuality(q)}
                className="rounded-lg py-1.5 text-sm disabled:opacity-40"
                style={quality === q ? { background: 'var(--accent)', color: 'var(--accent-fg)' } : field}>
                {QUALITY_LABELS[q]}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-col gap-1 text-xs" style={{ color: 'var(--text-2)' }}>
          En-boy
          <div className="flex flex-wrap gap-1">
            <button onClick={() => setAspect(null)} className="rounded-lg px-2 py-1" style={aspect === null ? { background: 'var(--accent)', color: 'var(--accent-fg)' } : field}>Oto</button>
            {ASPECTS.map((a) => (
              <button key={a} onClick={() => setAspect(a)} className="rounded-lg px-2 py-1" style={aspect === a ? { background: 'var(--accent)', color: 'var(--accent-fg)' } : field}>{a}</button>
            ))}
          </div>
        </div>

        <label className="flex flex-col gap-1 text-xs" style={{ color: 'var(--text-2)' }}>
          Seed (boş = rastgele)
          <input value={seed} onChange={(e) => setSeed(e.target.value.replace(/\D/g, ''))} className="rounded-lg p-2 text-sm" style={field} />
        </label>

        <div className="flex flex-col gap-1 text-xs" style={{ color: 'var(--text-2)' }}>
          <div className="flex items-center justify-between">
            LoRA ({loras.length}/3)
            <button disabled={loras.length >= 3 || !info?.loras.length}
              onClick={() => setLoras((l) => [...l, { name: info!.loras[0], strength: 1 }])}
              className="inline-flex items-center gap-1 disabled:opacity-40"><Plus size={12} /> Ekle</button>
          </div>
          {loras.map((l, i) => (
            <div key={i} className="flex items-center gap-1">
              <select value={l.name} onChange={(e) => setLoras((ls) => ls.map((x, j) => j === i ? { ...x, name: e.target.value } : x))}
                className="min-w-0 flex-1 rounded-lg p-1.5 text-xs" style={field}>
                {info?.loras.map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
              <input type="number" step={0.05} min={-2} max={2} value={l.strength}
                onChange={(e) => setLoras((ls) => ls.map((x, j) => j === i ? { ...x, strength: Number(e.target.value) } : x))}
                className="w-16 rounded-lg p-1.5 text-xs" style={field} />
              <button onClick={() => setLoras((ls) => ls.filter((_, j) => j !== i))} title="Kaldır"><X size={14} /></button>
            </div>
          ))}
        </div>

        <button onClick={send} disabled={!request.trim() || submit.isPending || !info?.comfy_online}
          className="inline-flex items-center justify-center gap-2 rounded-lg py-2 text-sm font-medium disabled:opacity-50"
          style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}>
          <Wand2 size={16} /> Üret
        </button>
        {submit.isError && <span className="text-xs" style={{ color: 'var(--error)' }}>İstek gönderilemedi.</span>}
      </div>

      <div className="flex min-w-0 flex-col gap-4">
        {active.length > 0 && (
          <div className="flex flex-wrap gap-3">
            {active.map((id) => <ImageJobCard key={id} jobId={id} onDone={onDone} />)}
          </div>
        )}
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-5">
          {galleryQ.data?.images.map((job) => <Thumb key={job.id} job={job} onClick={() => setSelected(job)} />)}
        </div>
        {galleryQ.data && galleryQ.data.images.length === 0 && active.length === 0 && (
          <p className="text-sm" style={{ color: 'var(--text-3)' }}>Henüz görsel yok.</p>
        )}
      </div>

      {selected && (
        <Detail job={selected} onClose={() => setSelected(null)}
          onRerun={(same) => rerun(selected, same)} onDelete={() => remove.mutate(selected.id)} />
      )}
    </div>
  )
}
```

- [ ] **Step 2: `App.tsx`** — lazy import listesine `const StudioPage = lazyPage(() => import('./pages/StudioPage'))`, panel route'larına `<Route path="/studio" element={<StudioPage />} />` (`/apikeys` satırının altına).

- [ ] **Step 3: `PanelLayout.tsx`**
  - lucide importuna `Image as ImageIcon` ekle; `import { useQuery } from '@tanstack/react-query'` ve `import { getMe } from '../api/auth'` ekle (`logout as apiLogout` ile aynı satırda birleştir).
  - `NavItem` arayüzüne `imageOnly?: boolean`.
  - `NAV_ITEMS`'ta `chat` öğesinin altına:
```ts
  { id: 'studio', label: 'Stüdyo', icon: ImageIcon, path: '/studio', match: (p) => p.startsWith('/studio'), imageOnly: true },
```
  - Bileşen içinde `visibleItems` tanımını değiştir:
```ts
  const { data: me } = useQuery({ queryKey: ['me'], queryFn: () => getMe().then((r) => r.data), staleTime: 60_000 })
  const visibleItems = NAV_ITEMS.filter((it) =>
    (!it.adminOnly || role === 'admin') &&
    (!it.imageOnly || role === 'admin' || Boolean(me?.can_generate_images)))
```

- [ ] **Step 4: `UsersTab.tsx`**
  - lucide importuna `Image as ImageIcon, ImageOff, Flame, Snowflake` ekle.
  - `setRole` mutasyonunun altına:
```tsx
  const setImagePerms = useMutation({
    mutationFn: ({ id, ...body }: { id: number; can_generate_images?: boolean; can_nsfw_images?: boolean }) =>
      api.patch(`/api/v2/admin/users/${id}/image-perms`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin', 'users'] }),
  })
```
  - İşlem butonlarında, `Oturumları Kapat` butonundan önce:
```tsx
                    {u.role !== 'admin' && (
                      <>
                        <ActionBtn
                          icon={u.can_generate_images ? <ImageIcon size={14} /> : <ImageOff size={14} />}
                          title={u.can_generate_images ? 'Görsel üretim: açık (kapat)' : 'Görsel üretim: kapalı (aç)'}
                          onClick={() => setImagePerms.mutate({ id: u.id, can_generate_images: !u.can_generate_images })} />
                        <ActionBtn
                          icon={u.can_nsfw_images ? <Flame size={14} /> : <Snowflake size={14} />}
                          title={u.can_nsfw_images ? 'Yetişkin içerik: açık (kapat)' : 'Yetişkin içerik: kapalı (aç)'}
                          onClick={() => setImagePerms.mutate({ id: u.id, can_nsfw_images: !u.can_nsfw_images })} />
                      </>
                    )}
```

- [ ] **Step 5: Derle**

Run: `cd web && npm run build`
Expected: hatasız.

---

### Task 13: ComfyUI kurulumu, model manifest'i, başlatma, Docker erişimi

**Files:**
- Create: `scripts/comfy_models.json`, `scripts/download_comfy_models.py`, `scripts/setup_comfyui.ps1`, `scripts/start_comfyui.bat`
- Modify: `docker-compose.yml` (environment), `set_env.example.bat`, `README.md` (yeni bölüm)

**Interfaces:**
- Produces: `models/` altında `image_presets.py` ve `workflow_builder.py`'deki adlarla birebir dosyalar; host'ta `127.0.0.1:8188`'de çalışan ComfyUI; container'dan erişim.

- [ ] **Step 1: `scripts/comfy_models.json`** (repo/dosya adları TAHMİNDİR — Step 3'te doğrulanacak; `dest` adları SABİTTİR ve değiştirilmez):
```json
{
  "files": [
    {"presets": ["chroma"], "repo": "lodestones/Chroma1-HD", "file": "Chroma1-HD.safetensors", "dest": "diffusion_models/chroma1_hd.safetensors"},
    {"presets": ["chroma"], "repo": "comfyanonymous/flux_text_encoders", "file": "t5xxl_fp8_e4m3fn_scaled.safetensors", "dest": "text_encoders/t5xxl_fp8_e4m3fn_scaled.safetensors"},
    {"presets": ["chroma", "zimage"], "repo": "Comfy-Org/z_image_turbo", "file": "split_files/vae/ae.safetensors", "dest": "vae/flux_ae.safetensors"},
    {"presets": ["zimage"], "repo": "Comfy-Org/z_image_turbo", "file": "split_files/diffusion_models/z_image_turbo_bf16.safetensors", "dest": "diffusion_models/z_image_turbo_bf16.safetensors"},
    {"presets": ["zimage"], "repo": "Comfy-Org/z_image_turbo", "file": "split_files/text_encoders/qwen_3_4b.safetensors", "dest": "text_encoders/qwen_3_4b.safetensors"},
    {"presets": ["qwen"], "repo": "unsloth/Qwen-Image-2512-GGUF", "file": "qwen-image-2512-Q8_0.gguf", "dest": "diffusion_models/qwen_image_2512_Q8_0.gguf"},
    {"presets": ["qwen"], "repo": "Comfy-Org/Qwen-Image_ComfyUI", "file": "split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors", "dest": "text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors"},
    {"presets": ["qwen"], "repo": "Comfy-Org/Qwen-Image_ComfyUI", "file": "split_files/vae/qwen_image_vae.safetensors", "dest": "vae/qwen_image_vae.safetensors"},
    {"presets": ["qwen"], "repo": "lightx2v/Qwen-Image-2512-Lightning", "file": "Qwen-Image-2512-Lightning-8steps-V1.0-bf16.safetensors", "dest": "loras/qwen_image_lightning_8step.safetensors"},
    {"presets": ["common"], "repo": "lokCX/4x-Ultrasharp", "file": "4x-UltraSharp.pth", "dest": "upscale_models/4x-UltraSharp.pth"},
    {"presets": ["common"], "repo": "Bingsu/adetailer", "file": "face_yolov8m.pt", "dest": "ultralytics/bbox/face_yolov8m.pt"}
  ]
}
```

- [ ] **Step 2: `scripts/download_comfy_models.py`**
```python
"""ComfyUI modellerini scripts/comfy_models.json'a gore indirir.

  python scripts/download_comfy_models.py --comfy-root C:\\AI\\ComfyUI_windows_portable\\ComfyUI --check
  python scripts/download_comfy_models.py --comfy-root ... [--only chroma,zimage]

Dosyalar manifest'teki "dest" adiyla kaydedilir (presetler bu adlari kullanir).
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

from huggingface_hub import hf_hub_download, list_repo_files

MANIFEST = Path(__file__).with_name("comfy_models.json")
EXTS = (".safetensors", ".gguf", ".pth", ".pt")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--comfy-root", required=True, type=Path)
    ap.add_argument("--only", default="", help="virgulle preset listesi (common her zaman dahil)")
    ap.add_argument("--check", action="store_true", help="indirmeden repo/dosya adlarini dogrula")
    args = ap.parse_args()
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    items = json.loads(MANIFEST.read_text("utf-8"))["files"]
    bad = 0
    for it in items:
        if only and not ({*it["presets"]} & (only | {"common"})):
            continue
        dest = args.comfy_root / "models" / it["dest"]
        if args.check:
            files = list_repo_files(it["repo"])
            if it["file"] in files:
                print(f"OK   {it['repo']}/{it['file']}")
            else:
                bad += 1
                print(f"YOK  {it['repo']}/{it['file']}")
                print("     adaylar:", [f for f in files if f.endswith(EXTS)][:25])
            continue
        if dest.exists():
            print(f"var  {dest}")
            continue
        tmp = dest.parent / ".hf_tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        print(f"indiriliyor {it['repo']}/{it['file']} -> {dest}")
        src = Path(hf_hub_download(repo_id=it["repo"], filename=it["file"], local_dir=tmp))
        src.replace(dest)
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 3: Manifest'i doğrula ve düzelt (indirme YOK)**

Run: `.venv/Scripts/python.exe scripts/download_comfy_models.py --comfy-root C:/AI/ComfyUI_windows_portable/ComfyUI --check`
Expected: her satır `OK`. `YOK` olan her satır için çıktıdaki `adaylar` listesinden doğru dosyayı seç (Lightning için adında `8step` geçen, 2512 uyumlu en yeni sürüm; Chroma için HD'nin ana `.safetensors`'ı) ve **yalnız `repo`/`file` alanlarını** güncelle; `dest` dokunulmaz. Repo hiç yoksa (404) Hugging Face'te `huggingface_hub.HfApi().list_models(search=...)` ile ara ve kullanıcıya seçenekleri göster. Tümü `OK` olana kadar tekrarla.

- [ ] **Step 4: `scripts/setup_comfyui.ps1`**
```powershell
# ComfyUI portable + custom node'lar + modeller (~65 GB). Kullanim:
#   powershell -ExecutionPolicy Bypass -File scripts\setup_comfyui.ps1 [-Root C:\AI]
param([string]$Root = "C:\AI")
$ErrorActionPreference = "Stop"
$portable = Join-Path $Root "ComfyUI_windows_portable"

if (-not (Test-Path $portable)) {
  New-Item -ItemType Directory -Force $Root | Out-Null
  $rel = Invoke-RestMethod "https://api.github.com/repos/comfyanonymous/ComfyUI/releases/latest"
  $asset = $rel.assets | Where-Object { $_.name -eq "ComfyUI_windows_portable_nvidia.7z" } | Select-Object -First 1
  if (-not $asset) { throw "Portable surum bulunamadi (release: $($rel.tag_name))" }
  $archive = Join-Path $Root $asset.name
  Write-Host "Indiriliyor: $($asset.browser_download_url)"
  Invoke-WebRequest $asset.browser_download_url -OutFile $archive
  $sevenZip = "C:\Program Files\7-Zip\7z.exe"
  if (Test-Path $sevenZip) { & $sevenZip x $archive "-o$Root" -y | Out-Null }
  else { tar -xf $archive -C $Root }
  if (-not (Test-Path $portable)) { throw "Arsiv acilamadi; 7-Zip kurun (winget install 7zip.7zip) ve tekrar deneyin" }
  Remove-Item $archive
}

$py = Join-Path $portable "python_embeded\python.exe"
$nodes = Join-Path $portable "ComfyUI\custom_nodes"
foreach ($repo in @("city96/ComfyUI-GGUF", "ltdrdata/ComfyUI-Impact-Pack", "ltdrdata/ComfyUI-Impact-Subpack")) {
  $dir = Join-Path $nodes ($repo.Split("/")[1])
  if (-not (Test-Path $dir)) { git clone --depth 1 "https://github.com/$repo.git" $dir }
  $req = Join-Path $dir "requirements.txt"
  if (Test-Path $req) { & $py -s -m pip install -r $req }
}

Write-Host "Modeller indiriliyor..."
& (Join-Path $PSScriptRoot "..\.venv\Scripts\python.exe") (Join-Path $PSScriptRoot "download_comfy_models.py") --comfy-root (Join-Path $portable "ComfyUI")
if ($LASTEXITCODE -ne 0) { throw "Model indirme basarisiz" }
Write-Host "Tamam. Baslatmak icin: scripts\start_comfyui.bat"
```

- [ ] **Step 5: `scripts/start_comfyui.bat`**
```bat
@echo off
REM ComfyUI'yi YALNIZ loopback'te baslatir. Kimlik dogrulamasi yoktur: DISARI ACMAYIN.
if "%COMFY_ROOT%"=="" set COMFY_ROOT=C:\AI\ComfyUI_windows_portable
cd /d "%COMFY_ROOT%"
.\python_embeded\python.exe -s ComfyUI\main.py --windows-standalone-build --listen 127.0.0.1 --port 8188 --disable-auto-launch
```

- [ ] **Step 6: Kullanıcı onayı al, kurulumu çalıştır**

Kullanıcıya sor: "ComfyUI portable (~2 GB) + custom node'lar + modeller (~65 GB, `C:\AI`) + `ollama pull huihui_ai/Qwen3.6-abliterated:35b` (~22 GB) indirilecek. Onaylıyor musun?" Onay gelirse:

Run: `powershell -ExecutionPolicy Bypass -File scripts\setup_comfyui.ps1` (arka planda, uzun sürer)
Run: `ollama pull huihui_ai/Qwen3.6-abliterated:35b`
Ardından `scripts\start_comfyui.bat`'ı arka planda başlat ve doğrula:
Run: `curl -s http://127.0.0.1:8188/system_stats`
Expected: JSON (`"system"`, `"devices"` alanları, RTX 4070 Ti SUPER görünür)

- [ ] **Step 7: Docker erişimi**

`docker-compose.yml` → `agent.environment` listesine:
```yaml
      # ComfyUI ana makinede (scripts/start_comfyui.bat, 127.0.0.1:8188):
      - COMFY_HOST=${COMFY_HOST:-http://host.docker.internal:8188}
      - IMAGE_PROMPT_MODEL=${IMAGE_PROMPT_MODEL:-huihui_ai/Qwen3.6-abliterated:35b}
```
`set_env.example.bat`'a (Ollama ayarlarının yanına) açıklamalı satırlar:
```bat
REM Gorsel uretim (ComfyUI host'ta, scripts\start_comfyui.bat)
set COMFY_HOST=http://127.0.0.1:8188
set IMAGE_PROMPT_MODEL=huihui_ai/Qwen3.6-abliterated:35b
```
Run: `docker compose up -d --build` ve ardından
`docker exec localagent-app python -c "import httpx;print(httpx.get('http://host.docker.internal:8188/system_stats',timeout=5).status_code)"`
Expected: `200`.
**200 gelmezse** (Docker Desktop host loopback'ini iletmiyorsa): kullanıcıya sor, onay alırsan `start_comfyui.bat`'ta `--listen 0.0.0.0` yap ve yalnız Docker/WSL alt ağına izin veren güvenlik duvarı kuralı ekle:
```powershell
New-NetFirewallRule -DisplayName "ComfyUI (yalniz Docker)" -Direction Inbound -LocalPort 8188 -Protocol TCP -RemoteAddress 172.16.0.0/12 -Action Allow
New-NetFirewallRule -DisplayName "ComfyUI engelle" -Direction Inbound -LocalPort 8188 -Protocol TCP -Action Block
```
(Bu, sistem güvenlik ayarı değişikliğidir: komutları kullanıcıya ver, kendisi çalıştırsın.)

- [ ] **Step 8: README** — `README.md`'ye "Görsel üretim (ComfyUI)" bölümü ekle: kurulum komutu, başlatma, `COMFY_HOST`/`IMAGE_PROMPT_MODEL`/`IMAGE_GEN_ENABLED` ayarları, presetler tablosu (spec'ten), "ComfyUI'yi asla Caddy'ye açma" uyarısı, admin panelinden kullanıcı bayraklarının açılması.

---

### Task 14: Gerçek ComfyUI'a karşı doğrulama + kalibrasyon

**Files:**
- Create: `scripts/image_smoke.py`
- Modify (gerekirse): `server/services/image_presets.py`, `server/services/workflow_builder.py` (`FACE_DETAILER_DEFAULTS`, `clip_type`), spec'teki süre tablosu

**Interfaces:**
- Consumes: `ComfyClient`, `PRESETS`, `QUALITIES`, `build`, `validate`

- [ ] **Step 1: `scripts/image_smoke.py`**
```python
"""ComfyUI duman testi + kalibrasyon (LLM kullanmaz).

  .venv\\Scripts\\python.exe scripts\\image_smoke.py --check   # workflow'lari /object_info ile dogrula
  .venv\\Scripts\\python.exe scripts\\image_smoke.py           # 3 preset x 3 kalite uret, sure + tepe VRAM
"""
import argparse
import asyncio
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server.services.comfy_client import ComfyClient  # noqa: E402
from server.services.image_presets import PRESETS, QUALITIES  # noqa: E402
from server.services.workflow_builder import build, validate  # noqa: E402

PROMPTS = {
    "chroma": "cinematic photo of a woman in a red coat on a rainy Istanbul street at night, neon reflections, 35mm",
    "zimage": "close-up portrait of an old fisherman at golden hour, weathered skin, shallow depth of field, 85mm lens",
    "qwen": 'a retro travel poster of Istanbul with the Galata tower, large bold title text "ISTANBUL" at the top, '
            'smaller text "LOCAL AGENT" at the bottom',
}
NEGATIVE = "low quality, blurry, jpeg artifacts, deformed hands, watermark"


class VramPeak(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.peak = 0
        self.stop = threading.Event()

    def run(self):
        while not self.stop.is_set():
            try:
                out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=5).stdout
                self.peak = max(self.peak, int(out.strip().splitlines()[0]))
            except Exception:
                pass
            self.stop.wait(0.5)


async def check(c: ComfyClient) -> int:
    info = await c.object_info()
    bad = 0
    for p in PRESETS.values():
        for q in QUALITIES:
            w, h = p.resolutions["1:1"]
            problems = validate(build(p, q, "test", "", w, h, 1, []), info)
            print(f"{p.key:7} {q:8} {'OK' if not problems else 'SORUN'}")
            for x in problems:
                print("    -", x)
            bad += bool(problems)
    return bad


async def run_all(c: ComfyClient, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    print("| preset | kalite | süre (sn) | tepe VRAM (MiB) |\n|---|---|---|---|")
    for p in PRESETS.values():
        for q in QUALITIES:
            w, h = p.resolutions["1:1"]
            wf = build(p, q, PROMPTS[p.key], NEGATIVE, w, h, 1234, [])
            mon = VramPeak()
            mon.start()
            t0 = time.monotonic()
            cid = uuid.uuid4().hex
            try:
                refs = await c.wait(await c.submit(wf, cid), cid, p.timeout_s * 2)
                (out_dir / f"{p.key}_{q}.png").write_bytes(await c.fetch_image(refs[-1]))
                dt = f"{time.monotonic() - t0:.1f}"
            except Exception as e:  # noqa: BLE001
                dt = f"HATA: {e}"
            mon.stop.set()
            print(f"| {p.key} | {q} | {dt} | {mon.peak} |")
            await c.free()


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--host", default="http://127.0.0.1:8188")
    args = ap.parse_args()
    c = ComfyClient(args.host, use_ws=False)
    if not await c.health():
        print("ComfyUI calismiyor:", args.host)
        return 2
    if args.check:
        return 1 if await check(c) else 0
    await run_all(c, ROOT / "data" / "image_smoke")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
```

- [ ] **Step 2: Workflow doğrulaması**

Run: `.venv/Scripts/python.exe scripts/image_smoke.py --check`
Expected: 9 satırın hepsi `OK`.
Sorun çıkarsa düzelt ve tekrar çalıştır:
  - `CLIPLoader.type: '...' bulunamadi` → `curl -s http://127.0.0.1:8188/object_info/CLIPLoader` çıktısındaki `type` seçeneklerinden doğru değeri `image_presets.py`'deki `clip_type`'a yaz (Chroma: `chroma`, Z-Image: `lumina2`, Qwen: `qwen_image` beklenir).
  - `FaceDetailer: zorunlu giris eksik: X` → `curl -s http://127.0.0.1:8188/object_info/FaceDetailer` ile varsayılanı bulup `FACE_DETAILER_DEFAULTS`'a ekle; artık olmayan bir anahtar ComfyUI'da hata verirse çıkar.
  - Model dosyası `bulunamadi` → Task 13 indirmesini kontrol et.
  - `UltralyticsDetectorProvider` çalışma anında "whitelist" hatası verirse: `ComfyUI/user/default/ComfyUI-Impact-Subpack/model-whitelist.txt` dosyasına `face_yolov8m.pt` satırını ekle.
  Her düzeltmeden sonra `.venv/Scripts/python.exe -m pytest tests -v` yine tamamen geçmeli (testler değeri değil yapıyı kontrol eder; bir test sabit bir değeri kontrol ediyorsa testi yeni değere güncelle).

- [ ] **Step 3: Kalibrasyon üretimi**

Ollama'daki büyük modelleri boşalt (ör. `ollama stop qwen3.6:35b-a3b-q4_K_M`), sonra:
Run: `.venv/Scripts/python.exe scripts/image_smoke.py`
Expected: 9 satırlık markdown tablo, `HATA` yok. `data/image_smoke/*.png` dosyalarını Read aracıyla aç ve gözle kontrol et (bozuk/siyah/gürültü görsel olmamalı; qwen posterinde "ISTANBUL" okunmalı).
  - Bir kombinasyon OOM verirse: qwen için önce Q8 yerine Q6_K/Q5_K_M GGUF dene (manifest + preset `unet` adı), chroma/zimage için `weight_dtype="fp8_e4m3fn"`.
  - Siyah/gürültülü görsel → sampler/scheduler/shift değerlerini ComfyUI'ın resmi örnek workflow'larıyla karşılaştırıp düzelt.
  - Tabloyu spec'teki "Presetler" bölümünün altına "Ölçülen süreler (2026-10-xx)" olarak ekle.

---

### Task 15: Uçtan uca doğrulama ve dağıtım

**Files:** (kod değişikliği yalnız bulunan hatalar için)

- [ ] **Step 1: Tüm testler + build**

Run: `.venv/Scripts/python.exe -m pytest tests -v` → hepsi PASS
Run: `cd web && npm run build` → hatasız

- [ ] **Step 2: Dağıt**

Run: `docker compose up -d --build`
Run: `docker compose logs --tail 50 agent` → başlangıç hatası yok, alembic `d1e2f3a4b5c6`'ya yükseltti.

- [ ] **Step 3: Tarayıcıda doğrula** (built-in browser, `http://127.0.0.1:9000`; giriş kullanıcı tarafından yapılır)
  1. Admin → Kullanıcılar: görsel/yetişkin bayrak butonları görünüyor, tıklayınca durum değişiyor.
  2. Menüde "Stüdyo" görünüyor; `/studio`'da presetler listeleniyor, ComfyUI uyarısı YOK, her presette kalite butonları aktif.
  3. Stüdyo'da "Otomatik" + "Kaliteli" ile Türkçe bir istek gönder → kart sırasıyla "Prompt yazılıyor → GPU bekleniyor → Çiziliyor %…" gösteriyor → görsel geliyor → galeride görünüyor → detayda son prompt + seed var → "Tekrar üret" aynı seed ile benzer görsel üretiyor.
  4. Sohbette "bana gece yağmurlu İstanbul sokağı çiz" yaz → model `generate_image` çağırıyor, yanıtın altında kart çıkıyor ve görsel tamamlanıyor; sayfa yenilenince kart kalıcı.
  5. Görsel üretilirken sohbette ikinci bir mesaj gönder → üretim bitince yanıt geliyor (kilit sırası çalışıyor, hata yok).
  6. Engellenen bir istek (guard test cümlelerinden biri) → iş `error`, Admin → Loglar'da `image_blocked` kaydı.
  7. `read_console_messages` → hata yok; ekran görüntüsünü kullanıcıya göster.

- [ ] **Step 4: Kullanıcıya rapor ver** — ölçülen süre tablosu, ekran görüntüsü, açık kalan konular (ör. Türkçe karakterlerin Qwen'de çizim kalitesi). Commit YAPMA; değişen dosya listesini ver.
