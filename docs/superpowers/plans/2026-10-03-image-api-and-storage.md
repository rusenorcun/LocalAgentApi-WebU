# Görsel API'si, Dış İstemci Teslimi, "Modeller & Depolama" ve Model İzinleri Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Yerel görsel üretimini API anahtarıyla dış istemcilere (CLI ajanlar, OpenCode) açmak, sonucu dosya/satır içi teslim etmek, admin için model+depolama sayfası eklemek ve görsel modellerini kullanıcı başına admin onayına bağlamak.

**Architecture:** Mevcut kuyruk/pipeline (`image_jobs` → `image_pipeline`) değişmez; yeni giriş kapısı `server/routers/images_api.py` (API anahtarı + scope). Model izni tek fonksiyonda (`image_perms.allowed_presets`) toplanır ve Stüdyo, API, sohbet aracı, prompt yazarı ve worker aynı fonksiyonu çağırır. İstemci tarafı iki küçük adaptör: `mcp/image_client.py` (+ FastMCP aracı) ve tek dosyalık `scripts/localagent-img.py`. Depolama raporu salt-okunur bir servis + admin uç + React sayfası.

**Tech Stack:** Python 3.12 (venv) / 3.11 (Docker), FastAPI, SQLAlchemy 2 async + aiosqlite, Alembic, httpx, Pillow, FastMCP (`mcp` 1.14); React 18 + TypeScript + @tanstack/react-query v5 + lucide-react; pytest (`asyncio_mode = auto`).

**Spec:** `docs/superpowers/specs/2026-10-03-image-api-and-storage-design.md`

## Global Constraints

- **COMMIT YOK.** Çalışma ağacında bu işle ilgisiz, commit'lenmemiş çok sayıda değişiklik var (`server/chat.py`, `data/chat.db`, `web/dist/*` silinmeleri dahil). Hiçbir görevde `git add` / `git commit` çalıştırma; commit'i kullanıcı yapacak. Her görevin sonunda yalnızca ilgili testleri çalıştır.
- Testler: `.venv/Scripts/python.exe -m pytest ...` (proje kökünden). Başlangıç durumu: `152 passed`. Frontend: `cd web && npm run build` (tsc + vite).
- ComfyUI yalnızca `127.0.0.1:8188`; hiçbir görev onu dışarı açmaz.
- Tek içerik sınırı `image_guard` + crafter `blocked` alanıdır; **başka içerik filtresi ekleme**. API yolu aynı hattı kullanır.
- Python yorumları kod tabanındaki gibi ASCII Türkçe ("Gorsel uretim kuyrugu"); kullanıcıya görünen metinler Türkçe karakterli.
- Yeni dış uç öneki: `/api/v2/openai/v1/images`. Teslim profilleri: `file`, `inline`, `both`. Etkin profil: istekteki `delivery` → anahtarın scope'u → `both`.
- `ApiKey` tablosunda şema değişikliği YOK (scope `ApiKey.scopes` içinde). Tek şema değişikliği: `users.allowed_image_presets` (TEXT, NULL).
- `SENSITIVE_PRESETS = ("chroma", "qwen21u")`. `users.allowed_image_presets`: `NULL` = varsayılan küme (hassaslar hariç), `""` = hiçbir model, `"a,b"` = tam liste. Admin her zaman tüm preset'leri kullanır.
- Yetki hata metinleri (birebir): `"Bu model için izniniz yok"` (403), `"Bu model için izniniz kaldırıldı"` (worker), `"Görsel motoru (ComfyUI) çalışmıyor"` (503).
- `IMAGE_API_MAX_ACTIVE` varsayılan `3`; aşılırsa `429` + `Retry-After: 30`.
- `save_dir` yalnızca `IMAGE_SAVE_ROOTS` (işletim sistemi yol ayırıcısıyla ayrılmış; varsayılan boş = yazma kapalı) içindeki klasörlere yazılır; dosya adı `<slug>-<seed>.png`, üzerine yazılmaz (`-2`, `-3`…). Slug yalnızca `[a-z0-9-]`, en çok 48 karakter.
- CLI çıkış kodları: 0 başarı, 2 yapılandırma/yetki, 3 sunucu/ComfyUI hatası, 4 zaman aşımı.

## File Structure

| Dosya | Sorumluluk |
|---|---|
| `server/services/image_presets.py` (değişir) | `SENSITIVE_PRESETS` sabiti |
| `server/services/image_perms.py` (değişir) | `allowed_presets`, `can_use_preset`, `serialize_presets` |
| `server/database.py` (değişir) | `User.allowed_image_presets`, `_add_missing_columns` |
| `alembic/versions/e1f2a3b4c5d6_add_user_allowed_image_presets.py` (yeni) | migration |
| `server/routers/images.py` (değişir) | Stüdyo uçlarında izin + `presets` filtresi + `sensitive` |
| `server/tools/image_tool.py` (değişir) | sohbet aracında izin kontrolü |
| `server/services/prompt_crafter.py` (değişir) | `allowed` kısıtı (system prompt, parse, fallback) |
| `server/services/image_pipeline.py` (değişir) | `JobSpec.allowed_presets`, crafter çıktısını kısıtla |
| `server/services/image_jobs.py` (değişir) | worker'da izni yeniden oku |
| `server/routers/admin.py` (değişir) | PATCH image-perms genişler, kullanıcı listesi, katalog ucu |
| `web/src/api/adminImages.ts`, `web/src/pages/admin/ImagePresetsDialog.tsx` (yeni), `UsersTab.tsx`, `StudioPage.tsx`, `api/images.ts` (değişir) | admin "Modeller" penceresi + Stüdyo boş durumu |
| `server/services/image_store.py` (değişir) | `ensure_preview`, `delete` önizlemeyi de siler |
| `server/config.py` (değişir) | `IMAGE_API_MAX_ACTIVE`, `COMFY_MODELS_DIR` |
| `server/routers/images_api.py` (yeni) + `server/main.py` | dış görsel API'si |
| `mcp/image_client.py` (yeni), `mcp/ollama_mcp.py` (değişir) | MCP aracı `generate_image` |
| `scripts/localagent-img.py` (yeni), `docs/agents-image-snippet.md` (yeni) | CLI + ajan talimatı |
| `server/services/storage_report.py` (yeni), `server/routers/system.py` | depolama raporu + `GET /api/v2/system/storage` |
| `Dockerfile`, `docker-compose.yml`, `.gitignore` | manifest kopyası + ComfyUI model klasörü bağlaması |
| `web/src/api/storage.ts`, `web/src/pages/panel/StoragePage.tsx` (yeni), `PanelLayout.tsx`, `App.tsx` | "Modeller & Depolama" sayfası |
| `README.md`, `mcp/README.md`, `ApiKeysPage.tsx` (değişir) | belgeler |

---

### Task 1: Model izinleri çekirdeği (DB + `allowed_presets`)

**Files:**
- Modify: `server/services/image_presets.py` (dosya sonu, `DEFAULT_PRESET` altı)
- Modify: `server/services/image_perms.py`
- Modify: `server/database.py` (`User` sınıfı, `init_db` içindeki ALTER döngüsü)
- Create: `alembic/versions/e1f2a3b4c5d6_add_user_allowed_image_presets.py`
- Test: `tests/test_image_perms.py` (yeni), `tests/test_migrations.py` (yeni)

**Interfaces:**
- Produces:
  - `image_presets.SENSITIVE_PRESETS: tuple[str, ...]`
  - `image_perms.allowed_presets(user) -> tuple[str, ...]` (PRESETS sırasında)
  - `image_perms.can_use_preset(user, preset: str) -> bool` (`"auto"` ancak küme boş değilse `True`)
  - `image_perms.serialize_presets(keys: Iterable[str]) -> str` (tekilleştirir, sırayı korur)
  - `database._add_missing_columns(conn) -> None` (async)
  - `User.allowed_image_presets` (`Text`, nullable)

- [ ] **Step 1: Write the failing tests**

`tests/test_image_perms.py`:

```python
from server.database import User
from server.services.image_perms import allowed_presets, can_use_preset, serialize_presets
from server.services.image_presets import PRESETS, SENSITIVE_PRESETS


def U(role="user", raw=None):
    return User(username="x", pass_hash="x", role=role, allowed_image_presets=raw)


def test_sensitive_constant():
    assert SENSITIVE_PRESETS == ("chroma", "qwen21u")


def test_default_excludes_sensitive():
    assert set(allowed_presets(U())) == {"zimage", "qwen", "qwen21"}


def test_admin_gets_everything_even_with_empty_string():
    assert set(allowed_presets(U("admin", ""))) == set(PRESETS)


def test_empty_string_means_no_model():
    assert allowed_presets(U(raw="")) == ()


def test_explicit_list_is_exact():
    assert set(allowed_presets(U(raw="zimage,chroma"))) == {"zimage", "chroma"}


def test_unknown_keys_and_spaces_ignored():
    assert set(allowed_presets(U(raw=" zimage , bogus ,,chroma "))) == {"zimage", "chroma"}


def test_order_follows_presets():
    assert allowed_presets(U(raw="qwen21u,chroma")) == ("chroma", "qwen21u")


def test_can_use_preset():
    u = U(raw="zimage")
    assert can_use_preset(u, "zimage") is True
    assert can_use_preset(u, "chroma") is False
    assert can_use_preset(u, "auto") is True
    assert can_use_preset(U(raw=""), "auto") is False


def test_serialize_presets_dedupes_and_keeps_order():
    assert serialize_presets(["zimage", "chroma", "zimage", " "]) == "zimage,chroma"
    assert serialize_presets([]) == ""
```

`tests/test_migrations.py`:

```python
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from alembic.config import Config
from alembic.script import ScriptDirectory

from server import database

ROOT = Path(__file__).resolve().parent.parent


def test_alembic_has_single_head():
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    assert ScriptDirectory.from_config(cfg).get_heads() == ["e1f2a3b4c5d6"]


async def test_add_missing_columns_adds_allowed_image_presets(tmp_path):
    eng = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'old.db'}", poolclass=NullPool)
    async with eng.begin() as conn:
        await conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(32))"))
        await conn.execute(text("CREATE TABLE models (id INTEGER PRIMARY KEY)"))
        await database._add_missing_columns(conn)
        await database._add_missing_columns(conn)  # ikinci cagri zararsiz olmali
        cols = {r[1] for r in (await conn.execute(text("PRAGMA table_info(users)"))).all()}
    await eng.dispose()
    assert {"allowed_image_presets", "can_generate_images", "can_nsfw_images"} <= cols
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_image_perms.py tests/test_migrations.py -v`
Expected: FAIL — `ImportError: cannot import name 'allowed_presets'` / `SENSITIVE_PRESETS`.

- [ ] **Step 3: Implement**

`server/services/image_presets.py` — dosyanın sonuna ekle:

```python
DEFAULT_PRESET = "zimage"

# Admin onayi gerektiren presetler: kullaniciya ozel izin verilmedikce kapali.
SENSITIVE_PRESETS = ("chroma", "qwen21u")
```
(`DEFAULT_PRESET = "zimage"` satırı zaten var; yalnızca altına `SENSITIVE_PRESETS` bloğunu ekle.)

`server/services/image_perms.py` — dosyanın tamamı:

```python
"""Gorsel uretim yetkileri. Admin her zaman yetkilidir."""
from typing import Iterable

from .image_presets import PRESETS, SENSITIVE_PRESETS


def can_generate(user) -> bool:
    return getattr(user, "role", None) == "admin" or bool(getattr(user, "can_generate_images", False))


def can_nsfw(user) -> bool:
    return getattr(user, "role", None) == "admin" or bool(getattr(user, "can_nsfw_images", False))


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


def serialize_presets(keys: Iterable[str]) -> str:
    return ",".join(dict.fromkeys(k.strip() for k in keys if k and k.strip()))
```

`server/database.py` — `User` sınıfında `can_nsfw_images` satırının altına:

```python
    allowed_image_presets = Column(Text, nullable=True)  # NULL=varsayilan kume, ''=hicbiri, 'a,b'=liste
```

`server/database.py` — `init_db` içindeki döngüyü fonksiyona çıkar. Şu bloğu:

```python
        # Model bazlı ayar kolonları (eski DB'lere ekleme — SQLite additive ALTER)
        for _ddl in (
            "ALTER TABLE models ADD COLUMN num_ctx INTEGER",
            "ALTER TABLE models ADD COLUMN num_gpu INTEGER",
            "ALTER TABLE models ADD COLUMN tune_auto BOOLEAN NOT NULL DEFAULT 1",
            "ALTER TABLE users ADD COLUMN can_generate_images BOOLEAN NOT NULL DEFAULT 0",
            "ALTER TABLE users ADD COLUMN can_nsfw_images BOOLEAN NOT NULL DEFAULT 0",
        ):
            try:
                await conn.execute(text(_ddl))
            except Exception:
                pass  # kolon zaten var
    await _seed_model_catalog()
```

şununla değiştir:

```python
        # Model bazlı ayar kolonları (eski DB'lere ekleme — SQLite additive ALTER)
        await _add_missing_columns(conn)
    await _seed_model_catalog()
```

ve `async def _update_tool_capabilities() -> None:` satırının hemen ÜSTÜNE ekle:

```python
async def _add_missing_columns(conn) -> None:
    """Eski DB'lere eksik kolonlari ekler (SQLite additive ALTER; var olan kolon sessizce atlanir)."""
    for ddl in (
        "ALTER TABLE models ADD COLUMN num_ctx INTEGER",
        "ALTER TABLE models ADD COLUMN num_gpu INTEGER",
        "ALTER TABLE models ADD COLUMN tune_auto BOOLEAN NOT NULL DEFAULT 1",
        "ALTER TABLE users ADD COLUMN can_generate_images BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE users ADD COLUMN can_nsfw_images BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE users ADD COLUMN allowed_image_presets TEXT",
    ):
        try:
            await conn.execute(text(ddl))
        except Exception:
            pass  # kolon zaten var
```

`alembic/versions/e1f2a3b4c5d6_add_user_allowed_image_presets.py`:

```python
"""add users.allowed_image_presets (admin onayli gorsel model izinleri)

Revision ID: e1f2a3b4c5d6
Revises: d1e2f3a4b5c6
Create Date: 2026-10-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e1f2a3b4c5d6"
down_revision: Union[str, None] = "d1e2f3a4b5c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as b:
        b.add_column(sa.Column("allowed_image_presets", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users", schema=None) as b:
        b.drop_column("allowed_image_presets")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_image_perms.py tests/test_migrations.py tests/test_image_db.py -v`
Expected: PASS (hepsi).

---

### Task 2: İzni Stüdyo uçlarında ve sohbet aracında uygula

**Files:**
- Modify: `server/routers/images.py` (imports, `presets`, `create_job`)
- Modify: `server/tools/image_tool.py`
- Modify: `tests/test_images_router.py` (yardımcı + iki mevcut test + yeni testler)
- Modify: `tests/test_image_tool.py` (yeni test)

**Interfaces:**
- Consumes: `image_perms.allowed_presets`, `image_perms.can_use_preset` (Task 1), `image_presets.SENSITIVE_PRESETS`.
- Produces: `GET /api/v2/images/presets` yalnızca izinli preset'leri döndürür ve her birine `"sensitive": bool` ekler; `POST /api/v2/images/jobs` izinsiz açık preset (veya boş küme + `auto`) için `403 "Bu model için izniniz yok"`.

- [ ] **Step 1: Write the failing tests**

`tests/test_images_router.py` — `make_user` yardımcısını şöyle değiştir:

```python
async def make_user(name, role="user", gen=False, nsfw=False, presets=None):
    async with database.async_session_maker() as s:
        u = User(username=name, pass_hash="x", role=role, can_generate_images=gen,
                 can_nsfw_images=nsfw, allowed_image_presets=presets)
        s.add(u)
        await s.commit()
        return u
```

Mevcut `test_presets_offline` içindeki küme iddiasını güncelle (varsayılan kullanıcı artık hassas modelleri görmez):

```python
    assert {p["key"] for p in body["presets"]} == {"zimage", "qwen", "qwen21"}
```

Mevcut `test_create_job_passes_effective_nsfw` içinde `"preset": "chroma"` → `"preset": "zimage"` ve son iddia `assert seen["preset"] == "zimage" and seen["loras"][0].name == "a.safetensors"` olsun.

Dosya sonuna ekle:

```python
async def test_presets_hide_unapproved_models_and_mark_sensitive(client_as):
    admin = await make_user("padm", role="admin")
    async with client_as(admin) as c:
        body = (await c.get("/api/v2/images/presets")).json()
    assert {p["key"] for p in body["presets"]} == {"chroma", "zimage", "qwen", "qwen21", "qwen21u"}
    assert {p["key"] for p in body["presets"] if p["sensitive"]} == {"chroma", "qwen21u"}

    granted = await make_user("pgr", gen=True, presets="zimage,qwen21u")
    async with client_as(granted) as c:
        keys = {p["key"] for p in (await c.get("/api/v2/images/presets")).json()["presets"]}
    assert keys == {"zimage", "qwen21u"}


async def test_create_job_forbidden_for_unapproved_preset(client_as, monkeypatch):
    enq = []

    async def fake_enqueue(**kw):
        enq.append(kw)
        return "j1"

    monkeypatch.setattr(image_jobs, "enqueue", fake_enqueue)
    u = await make_user("pj1", gen=True)
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/jobs", json={"request": "x", "preset": "qwen21u"})
        assert r.status_code == 403 and r.json()["detail"] == "Bu model için izniniz yok"
        assert enq == []
        assert (await c.post("/api/v2/images/jobs", json={"request": "x", "preset": "auto"})).status_code == 200
    u.allowed_image_presets = "qwen21u"   # admin onayi
    async with client_as(u) as c:
        assert (await c.post("/api/v2/images/jobs", json={"request": "x", "preset": "qwen21u"})).status_code == 200


async def test_create_job_with_no_models_is_forbidden_even_for_auto(client_as):
    u = await make_user("pj2", gen=True, presets="")
    async with client_as(u) as c:
        r = await c.post("/api/v2/images/jobs", json={"request": "x", "preset": "auto"})
        assert r.status_code == 403
        assert (await c.get("/api/v2/images/presets")).json()["presets"] == []
```

`tests/test_image_tool.py` — dosya sonuna ekle:

```python
async def test_tool_refuses_unapproved_preset_but_allows_auto(monkeypatch):
    calls = []

    async def fake_enqueue(**kw):
        calls.append(kw)
        return "job9"

    monkeypatch.setattr(image_jobs, "enqueue", fake_enqueue)
    monkeypatch.setattr(image_tool, "comfy_factory", lambda: FakeComfy())
    u = await make_user(username="lim", can_generate_images=True)
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    res = await REGISTRY["generate_image"].run({"request": "kedi", "preset": "chroma"})
    assert "izni yok" in res and calls == []
    res = await REGISTRY["generate_image"].run({"request": "kedi", "preset": "auto"})
    assert res["images"][0]["job_id"] == "job9" and len(calls) == 1


async def test_tool_with_no_models_refuses_auto(monkeypatch):
    monkeypatch.setattr(image_tool, "comfy_factory", lambda: FakeComfy())
    u = await make_user(username="none", can_generate_images=True, allowed_image_presets="")
    tool_context.set({"user_id": u.id, "chat_id": "c1"})
    assert "izni yok" in await REGISTRY["generate_image"].run({"request": "kedi"})
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_images_router.py tests/test_image_tool.py -v`
Expected: FAIL — yeni testler (`KeyError: 'sensitive'`, 403 beklenirken 200, vb.) ve güncellenen `test_presets_offline`.

- [ ] **Step 3: Implement**

`server/routers/images.py`:

1. Import satırlarını değiştir:
```python
from ..services.image_perms import allowed_presets, can_generate, can_nsfw, can_use_preset
from ..services.image_presets import PRESETS, QUALITIES, SENSITIVE_PRESETS, LoraRef
```
2. `presets` fonksiyonunda `out = []` ve `for p in PRESETS.values():` satırlarını şöyle yap:
```python
    out = []
    allowed = set(allowed_presets(user))
    for p in PRESETS.values():
        if p.key not in allowed:
            continue
        available, missing = [], []
```
3. Aynı fonksiyondaki `out.append({...})` içine `sensitive` ekle:
```python
        out.append({"key": p.key, "label": p.label, "description": p.description,
                    "aspects": list(p.resolutions), "supports_negative": p.supports_negative,
                    "available_qualities": available, "missing": missing,
                    "sensitive": p.key in SENSITIVE_PRESETS})
```
4. `create_job` başına (enqueue'dan önce) ekle:
```python
    if not can_use_preset(user, body.preset):
        raise HTTPException(status_code=403, detail="Bu model için izniniz yok")
```

`server/tools/image_tool.py`:

1. Import: `from ..services.image_perms import can_generate, can_nsfw, can_use_preset`
2. `can_generate` kontrolünden hemen sonra (ComfyUI kontrolünden önce):
```python
    if not can_use_preset(user, preset):
        if preset == "auto":
            return ("Bu kullanıcının hiçbir görsel modeli için izni yok; kullanıcıya "
                    "yöneticiden izin istemesini söyle.")
        return ("Bu kullanıcının seçtiği görsel modeli için izni yok; 'auto' kullan ya da "
                "kullanıcıya yöneticiden izin istemesini söyle.")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_images_router.py tests/test_image_tool.py -v`
Expected: PASS.

---

### Task 3: Prompt yazarı, pipeline ve worker'da izin kısıtı

**Files:**
- Modify: `server/services/prompt_crafter.py`
- Modify: `server/services/image_pipeline.py` (`JobSpec`, `run`)
- Modify: `server/services/image_jobs.py` (`_process`)
- Test: `tests/test_prompt_crafter.py`, `tests/test_image_pipeline.py`, `tests/test_image_jobs.py` (ekleme)

**Interfaces:**
- Consumes: `image_perms.allowed_presets` (Task 1).
- Produces:
  - `prompt_crafter.system_prompt(preset, allow_nsfw, allowed=None)`, `parse(..., allowed=None)`, `fallback(..., allowed=None)`, `craft(..., allowed=None)`; `allowed` = izinli anahtar demeti ya da `None` (kısıt yok → eski davranış bire bir).
  - `image_pipeline.JobSpec.allowed_presets: tuple[str, ...] | None = None`. `None` ise crafter eski 4 argümanla çağrılır; değilse `allowed=` kwarg'ı da geçilir ve crafter sonucu izinli olana düşürülür (öncelik: `zimage` izinliyse o, değilse listedeki ilk).
  - Worker: izin her iş çalışırken yeniden okunur; izinsiz → `status="error"`, `error="Bu model için izniniz kaldırıldı"` (hiç model izni yoksa `"Hiçbir model için izniniz yok"`).

- [ ] **Step 1: Write the failing tests**

`tests/test_prompt_crafter.py` sonuna ekle:

```python
def test_system_prompt_lists_only_allowed_presets():
    sp = pc.system_prompt("auto", allow_nsfw=True, allowed=("zimage", "qwen21"))
    assert '"zimage"' in sp and '"qwen21"' in sp
    assert '"chroma"' not in sp and '"qwen21u"' not in sp and "Chroma:" not in sp
    assert "Z-Image Turbo" in sp


def test_system_prompt_unrestricted_is_unchanged():
    sp = pc.system_prompt("auto", allow_nsfw=True)
    assert 'one of "chroma", "zimage", "qwen", "qwen21", "qwen21u"' in sp
    assert '"qwen21u": the subject is politically' in sp


def test_parse_drops_disallowed_choice():
    import json
    raw = json.dumps({"preset": "chroma", "prompt": "p", "negative": "", "aspect": "1:1", "title": "t"})
    kw = dict(request="x", requested_preset="auto", requested_aspect=None, allow_nsfw=True)
    assert pc.parse(raw, allowed=("qwen", "zimage"), **kw).preset == "zimage"
    assert pc.parse(raw, allowed=("qwen",), **kw).preset == "qwen"
    assert pc.parse(raw, allowed=("chroma",), **kw).preset == "chroma"


def test_fallback_respects_allowed():
    assert pc.fallback("x", "chroma", None, True, None, allowed=("zimage",)).preset == "zimage"
    assert pc.fallback("x", "chroma", None, True, None).preset == "chroma"
```

`tests/test_image_pipeline.py` sonuna ekle:

```python
async def test_crafter_choice_is_restricted_to_allowed_presets():
    seen = {}

    async def crafter(request, preset, aspect, allow_nsfw, **kw):
        seen.update(kw)
        return CraftResult(preset="chroma", prompt="p", negative="", aspect="1:1", title="T")

    res = await run(ip.JobSpec(request="kedi", allowed_presets=("qwen", "zimage")), FakeComfy(), crafter)
    assert res.preset == "zimage" and seen == {"allowed": ("qwen", "zimage")}


async def test_skip_craft_is_restricted_too():
    res = await run(ip.JobSpec(request="kedi", preset="chroma", skip_craft=True,
                               allowed_presets=("zimage",)), FakeComfy())
    assert res.preset == "zimage"


async def test_unrestricted_spec_keeps_four_arg_crafter():
    res = await run(ip.JobSpec(request="kedi"), FakeComfy())
    assert res.preset == "chroma"
```

`tests/test_image_jobs.py` sonuna ekle:

```python
async def test_worker_passes_allowed_presets_from_user(monkeypatch, user_id):
    seen = {}

    async def fake_run(spec, *, comfy, on_stage, should_free):
        seen["allowed"] = spec.allowed_presets
        return image_pipeline.JobResult(preset="zimage", quality=spec.quality, title="K",
                                        final_prompt="p", negative="", seed=1, width=64,
                                        height=64, workflow={}, png=png())

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    await image_jobs.start()
    jid = await image_jobs.enqueue(user_id=user_id, request="kedi")
    await wait_status(jid)
    assert seen["allowed"] == ("zimage", "qwen", "qwen21")   # varsayilan kume


async def test_permission_revoked_while_queued_errors(monkeypatch, user_id):
    called = []

    async def fake_run(spec, **kw):
        called.append(spec)
        raise AssertionError("calismamali")

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    jid = await image_jobs.enqueue(user_id=user_id, request="x", preset="chroma")  # worker henuz yok
    async with database.async_session_maker() as s:
        u = await s.get(User, user_id)
        u.allowed_image_presets = "zimage"        # admin izni geri aldi
        await s.commit()
    await image_jobs.start()
    row = await wait_status(jid)
    assert row.status == "error" and row.error == "Bu model için izniniz kaldırıldı"
    assert called == []


async def test_user_with_no_models_errors(monkeypatch, user_id):
    async def fake_run(spec, **kw):
        raise AssertionError("calismamali")

    monkeypatch.setattr(image_jobs, "run_pipeline", fake_run)
    async with database.async_session_maker() as s:
        u = await s.get(User, user_id)
        u.allowed_image_presets = ""
        await s.commit()
    jid = await image_jobs.enqueue(user_id=user_id, request="x")
    await image_jobs.start()
    row = await wait_status(jid)
    assert row.status == "error" and row.error == "Hiçbir model için izniniz yok"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_prompt_crafter.py tests/test_image_pipeline.py tests/test_image_jobs.py -v`
Expected: FAIL — `TypeError: system_prompt() got an unexpected keyword argument 'allowed'`, `JobSpec ... unexpected keyword 'allowed_presets'`.

- [ ] **Step 3: Implement**

`server/services/prompt_crafter.py`:

1. `_BASE` içindeki preset satırını şablonlaştır — şu satırı:
```
  "preset": one of "chroma", "zimage", "qwen", "qwen21", "qwen21u"
```
şununla değiştir:
```
  "preset": one of {preset_enum}
```
2. `_ROUTING`'in altına ekle:
```python
_ROUTE_LINES = {
    "qwen21u": ('  - "qwen21u": the subject is politically, racially, religiously or otherwise '
                'sensitive and is NOT sexual: an uncensored text encoder is needed.'),
    "qwen21": ('  - "qwen21": the image must contain readable text, or is a complex multi-object '
               'composition with precise layout, or the user wants the highest quality / native 2K detail.'),
    "chroma": '  - "chroma": the request contains adult/explicit content{chroma_note}.',
    "zimage": '  - "zimage": everything else (photography, portraits, scenes, art) — fastest.',
    "qwen": '  - "qwen": older Qwen-Image-2512 preset: only use it when the user names it.',
}


def _enum(keys) -> str:
    return ", ".join(f'"{k}"' for k in keys)


def _restricted_routing(keys: list[str], allow_nsfw: bool) -> str:
    note = "" if allow_nsfw else " (not allowed for this user — choose another allowed preset)"
    lines = [f"Preset choice (ONLY these presets may be used: {_enum(keys)}):"]
    lines += [_ROUTE_LINES[k].format(chroma_note=note) for k in ("qwen21u", "qwen21", "chroma", "zimage", "qwen")
              if k in keys]
    lines.append("If the best-suited preset is not in the list, use the closest allowed one.")
    return "\n".join(lines)


def _pick_allowed(preset: str, allowed) -> str:
    if allowed is None or preset in allowed:
        return preset
    return DEFAULT_PRESET if DEFAULT_PRESET in allowed else next(iter(allowed), preset)
```
3. `system_prompt` fonksiyonunu şöyle değiştir:
```python
def system_prompt(preset: str, allow_nsfw: bool, allowed=None) -> str:
    keys = [k for k in PRESETS if allowed is None or k in allowed]
    parts = [_BASE.format(preset_enum=_enum(keys))]
    if preset in PRESETS:
        parts.append(f'The preset is fixed: use "{preset}".\n{PRESETS[preset].style_hint}')
    else:
        if allowed is None:
            note = "" if allow_nsfw else " (not allowed for this user — use zimage instead)"
            parts.append(_ROUTING.format(chroma_note=note))
        else:
            parts.append(_restricted_routing(keys, allow_nsfw))
        parts.append("Style per preset:\n" + "\n".join(f"- {PRESETS[k].style_hint}" for k in keys))
    parts.append(_NSFW_ON if allow_nsfw else _NSFW_OFF)
    return "\n\n".join(parts)
```
4. `parse` imzasına `allowed=None` ekle ve `preset` belirlendikten sonra (DEFAULT_PRESET düşüşünden hemen sonra):
```python
def parse(raw: str, *, request: str, requested_preset: str, requested_aspect: str | None,
          allow_nsfw: bool, allowed=None) -> CraftResult:
    ...
    if preset not in PRESETS:
        preset = DEFAULT_PRESET
    preset = _pick_allowed(preset, allowed)
```
5. `fallback` imzası `def fallback(request, preset="auto", aspect=None, allow_nsfw=False, negative=None, allowed=None)`; `preset=` alanı: `preset=_pick_allowed(preset if preset in PRESETS else DEFAULT_PRESET, allowed),`.
6. `craft` imzası `async def craft(request, preset="auto", aspect=None, allow_nsfw=False, *, transport=None, allowed=None)`; içinde `system_prompt(preset, allow_nsfw, allowed)`, `parse(..., allow_nsfw=allow_nsfw, allowed=allowed)` ve son satır `return fallback(request, preset, aspect, allow_nsfw, allowed=allowed)`.

`server/services/image_pipeline.py`:

1. `from .image_presets import PRESETS, QUALITIES, LoraRef, target_size` satırına `DEFAULT_PRESET` ekle (`DEFAULT_PRESET` `image_presets`'te tanımlı).
2. `JobSpec`'e alan ekle: `allowed_presets: tuple[str, ...] | None = None`
3. `run` içinde crafter çağrısı bloğunu şöyle değiştir:
```python
    on_stage("prompt", None)
    allowed = spec.allowed_presets
    if spec.skip_craft:
        cr = prompt_crafter.fallback(spec.request, spec.preset, spec.aspect,
                                     spec.allow_nsfw, spec.negative, allowed=allowed)
    else:
        extra = {} if allowed is None else {"allowed": allowed}
        cr = await crafter(spec.request, spec.preset, spec.aspect, spec.allow_nsfw, **extra)
    if allowed is not None and cr.preset not in allowed:
        cr.preset = DEFAULT_PRESET if DEFAULT_PRESET in allowed else allowed[0]
    if cr.blocked or image_guard.is_blocked(cr.prompt):
        raise Blocked()
```
(`allowed` boş olamaz: worker boş kümeyi pipeline'a hiç göndermez.)

`server/services/image_jobs.py`:

1. Importlar: `from ..database import GeneratedImage, User` ve `from . import image_perms, image_pipeline, image_store`.
2. `_process` içinde `row.status = "running"; await s.commit()` satırlarından hemen sonra, `spec = ...` oluşturulmadan ÖNCE izni hesapla; `spec`'e `allowed_presets` ekle:
```python
        row.status = "running"
        await s.commit()
        user = await s.get(User, row.user_id)
        allowed = image_perms.allowed_presets(user) if user is not None else ()
        denied = None
        if not allowed:
            denied = "Hiçbir model için izniniz yok"
        elif row.preset and row.preset not in allowed:
            denied = "Bu model için izniniz kaldırıldı"
        spec = image_pipeline.JobSpec(
            request=row.user_prompt, preset=row.preset or "auto", quality=row.quality,
            aspect=row.aspect, seed=row.seed,
            loras=[LoraRef(**x) for x in json.loads(row.loras_json or "[]")],
            allow_nsfw=bool(row.nsfw), skip_craft=bool(row.skip_craft),
            negative=row.negative_prompt, allowed_presets=allowed,
        )
        user_id = row.user_id
```
3. İptal bayrağı bloğunun ardına `elif` ekle. Şu satırları:
```python
    if job_id in _cancel_requested:
        _cancel_requested.discard(job_id)
        status, error, result, paths, blocked = "cancelled", "İptal edildi", None, None, False
    else:
```
şöyle değiştir:
```python
    if job_id in _cancel_requested:
        _cancel_requested.discard(job_id)
        status, error, result, paths, blocked = "cancelled", "İptal edildi", None, None, False
    elif denied:
        status, error, result, paths, blocked = "error", denied, None, None, False
    else:
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_prompt_crafter.py tests/test_image_pipeline.py tests/test_image_jobs.py tests/test_model_gate_image.py -v`
Expected: PASS (mevcut `test_spec_is_rebuilt_from_row` dahil; o test spec'i alan alan karşılaştırıyorsa `allowed_presets` yeni alanını yok sayar — bozulursa yalnızca o iddiayı yeni alanla güncelle).

---

### Task 4: Admin API — model izinleri

**Files:**
- Modify: `server/routers/admin.py`
- Test: `tests/test_admin_image_presets.py` (yeni)

**Interfaces:**
- Consumes: `allowed_presets`, `serialize_presets` (Task 1), `PRESETS`, `SENSITIVE_PRESETS`.
- Produces:
  - `PATCH /api/v2/admin/users/{id}/image-perms` gövdesine `allowed_image_presets: list[str] | null` (alan hiç gönderilmezse dokunulmaz; `null` = varsayılana dön; bilinmeyen anahtar → 422). Yanıt `allowed_image_presets` (list|null) ve `effective_image_presets` (list) içerir. Audit: `admin_set_image_presets`.
  - `GET /api/v2/admin/users` her kullanıcıda `allowed_image_presets: list[str] | null` ve `effective_image_presets: list[str]`.
  - `GET /api/v2/admin/image-presets` → `[{"key","label","sensitive"}]`.

- [ ] **Step 1: Write the failing tests**

`tests/test_admin_image_presets.py`:

```python
import httpx
import pytest
from sqlalchemy import select

from server import database
from server.auth_v2 import current_user
from server.database import AuditLog, User
from server.main import app


async def make_user(name, role="user", **kw):
    async with database.async_session_maker() as s:
        u = User(username=name, pass_hash="x", role=role, **kw)
        s.add(u)
        await s.commit()
        return u


@pytest.fixture
def client_as():
    def _as(user):
        app.dependency_overrides[current_user] = lambda: user
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    yield _as
    app.dependency_overrides.clear()


async def _fresh(uid):
    async with database.async_session_maker() as s:
        return await s.get(User, uid)


async def test_patch_sets_list_and_users_endpoint_reports_effective(client_as):
    admin = await make_user("a1", role="admin")
    t = await make_user("t1", can_generate_images=True)
    async with client_as(admin) as c:
        r = await c.patch(f"/api/v2/admin/users/{t.id}/image-perms",
                          json={"allowed_image_presets": ["zimage", "chroma", "zimage"]})
        assert r.status_code == 200
        assert r.json()["allowed_image_presets"] == ["zimage", "chroma"]
        assert r.json()["effective_image_presets"] == ["chroma", "zimage"]
        users = (await c.get("/api/v2/admin/users")).json()["users"]
    row = next(u for u in users if u["id"] == t.id)
    assert row["allowed_image_presets"] == ["zimage", "chroma"]
    assert row["effective_image_presets"] == ["chroma", "zimage"]
    assert (await _fresh(t.id)).allowed_image_presets == "zimage,chroma"
    async with database.async_session_maker() as s:
        log = (await s.execute(select(AuditLog).where(AuditLog.action == "admin_set_image_presets"))).scalar_one()
    assert "t1" in log.detail and "varsayılan" in log.detail and "zimage,chroma" in log.detail


async def test_patch_null_resets_to_default_and_empty_list_means_none(client_as):
    admin = await make_user("a2", role="admin")
    t = await make_user("t2", allowed_image_presets="chroma")
    async with client_as(admin) as c:
        r = await c.patch(f"/api/v2/admin/users/{t.id}/image-perms", json={"allowed_image_presets": None})
        assert r.json()["allowed_image_presets"] is None
        assert r.json()["effective_image_presets"] == ["zimage", "qwen", "qwen21"]
        r = await c.patch(f"/api/v2/admin/users/{t.id}/image-perms", json={"allowed_image_presets": []})
        assert r.json()["allowed_image_presets"] == [] and r.json()["effective_image_presets"] == []
    assert (await _fresh(t.id)).allowed_image_presets == ""


async def test_unknown_preset_is_422_and_changes_nothing(client_as):
    admin = await make_user("a3", role="admin")
    t = await make_user("t3", allowed_image_presets="zimage")
    async with client_as(admin) as c:
        r = await c.patch(f"/api/v2/admin/users/{t.id}/image-perms",
                          json={"can_nsfw_images": True, "allowed_image_presets": ["zimage", "dalle"]})
    assert r.status_code == 422
    fresh = await _fresh(t.id)
    assert fresh.allowed_image_presets == "zimage" and fresh.can_nsfw_images is False


async def test_flag_only_patch_does_not_touch_presets(client_as):
    admin = await make_user("a4", role="admin")
    t = await make_user("t4", allowed_image_presets="chroma")
    async with client_as(admin) as c:
        r = await c.patch(f"/api/v2/admin/users/{t.id}/image-perms", json={"can_generate_images": True})
    assert r.status_code == 200
    assert (await _fresh(t.id)).allowed_image_presets == "chroma"
    async with database.async_session_maker() as s:
        n = (await s.execute(select(AuditLog).where(AuditLog.action == "admin_set_image_presets"))).all()
    assert n == []


async def test_catalog_and_non_admin_forbidden(client_as):
    admin = await make_user("a5", role="admin")
    user = await make_user("u5")
    async with client_as(admin) as c:
        cat = (await c.get("/api/v2/admin/image-presets")).json()
    assert {x["key"] for x in cat} == {"chroma", "zimage", "qwen", "qwen21", "qwen21u"}
    assert {x["key"] for x in cat if x["sensitive"]} == {"chroma", "qwen21u"}
    assert all(x["label"] for x in cat)
    async with client_as(user) as c:
        assert (await c.get("/api/v2/admin/image-presets")).status_code == 403
        assert (await c.patch(f"/api/v2/admin/users/{user.id}/image-perms",
                              json={"allowed_image_presets": ["chroma"]})).status_code == 403
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_admin_image_presets.py -v`
Expected: FAIL — `KeyError: 'allowed_image_presets'` / 404 katalog ucunda.

- [ ] **Step 3: Implement**

`server/routers/admin.py`:

1. Importlara ekle:
```python
from ..services.image_perms import allowed_presets, serialize_presets
from ..services.image_presets import PRESETS, SENSITIVE_PRESETS
```
2. `_utcnow` altına yardımcılar:
```python
def _raw_presets(u: User) -> list[str] | None:
    raw = u.allowed_image_presets
    return None if raw is None else [x.strip() for x in raw.split(",") if x.strip()]


def _presets_label(raw: str | None) -> str:
    return "varsayılan" if raw is None else (raw or "(hiçbiri)")
```
3. `list_users` içindeki dict'e `"can_nsfw_images"` satırından sonra ekle:
```python
            "allowed_image_presets": _raw_presets(u),
            "effective_image_presets": list(allowed_presets(u)),
```
4. `ImagePermsPatch` ve `set_image_perms`'i şöyle yeniden yaz:
```python
class ImagePermsPatch(BaseModel):
    can_generate_images: bool | None = None
    can_nsfw_images: bool | None = None
    # Alan hic gonderilmezse dokunulmaz; null = varsayilana don; liste = tam izin kumesi.
    allowed_image_presets: list[str] | None = None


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
    preset_change = "allowed_image_presets" in body.model_fields_set
    if preset_change and body.allowed_image_presets is not None:
        unknown = [k for k in body.allowed_image_presets if k not in PRESETS]
        if unknown:
            raise HTTPException(status_code=422, detail=f"Bilinmeyen model: {', '.join(unknown)}")
    old_presets = target.allowed_image_presets
    if body.can_generate_images is not None:
        target.can_generate_images = body.can_generate_images
    if body.can_nsfw_images is not None:
        target.can_nsfw_images = body.can_nsfw_images
    if preset_change:
        target.allowed_image_presets = (
            None if body.allowed_image_presets is None else serialize_presets(body.allowed_image_presets))
    await db.commit()
    await audit("admin_set_image_perms", user_id=admin.id, username=admin.username,
                detail=f"{target.username}: gen={target.can_generate_images} nsfw={target.can_nsfw_images}")
    if preset_change:
        await audit("admin_set_image_presets", user_id=admin.id, username=admin.username,
                    detail=f"{target.username}: {_presets_label(old_presets)} → "
                           f"{_presets_label(target.allowed_image_presets)}")
    return {"username": target.username,
            "can_generate_images": bool(target.can_generate_images),
            "can_nsfw_images": bool(target.can_nsfw_images),
            "allowed_image_presets": _raw_presets(target),
            "effective_image_presets": list(allowed_presets(target))}


@router.get("/image-presets")
async def image_preset_catalog(admin: User = Depends(require_admin)):
    """Statik preset katalogu (ComfyUI'dan bagimsiz): Admin > Kullanicilar > Modeller penceresi."""
    return [{"key": p.key, "label": p.label, "sensitive": p.key in SENSITIVE_PRESETS}
            for p in PRESETS.values()]
```
(`test_images_router.py::test_admin_sets_image_perms_and_me_reports` audit sayacı `admin_set_image_perms` için hâlâ geçerli.)

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_admin_image_presets.py tests/test_images_router.py -v`
Expected: PASS.

---

### Task 5: Admin arayüzü — "Modeller" penceresi ve Stüdyo boş durumu

**Files:**
- Create: `web/src/api/adminImages.ts`
- Create: `web/src/pages/admin/ImagePresetsDialog.tsx`
- Modify: `web/src/pages/admin/UsersTab.tsx`
- Modify: `web/src/api/images.ts` (`PresetInfo.sensitive`)
- Modify: `web/src/pages/StudioPage.tsx` (boş durum)

**Interfaces:**
- Consumes: Task 4 uçları (`GET /api/v2/admin/image-presets`, `PATCH .../image-perms`, kullanıcı listesindeki `effective_image_presets`), Task 2 (`presets[].sensitive`, boş liste).
- Produces: `AdminUserRow` tipi, `getImagePresetCatalog()`, `setUserImagePresets(userId, presets|null)`, `<ImagePresetsDialog user onClose />`.

- [ ] **Step 1: Implement**

`web/src/api/adminImages.ts`:

```ts
import { api } from './client'

export interface PresetCatalogItem { key: string; label: string; sensitive: boolean }
export interface AdminUserRow {
  id: number
  username: string
  allowed_image_presets?: string[] | null
  effective_image_presets?: string[]
}

export const getImagePresetCatalog = () =>
  api.get<PresetCatalogItem[]>('/api/v2/admin/image-presets').then((r) => r.data)

// null = varsayilana don; liste = tam izin kumesi
export const setUserImagePresets = (userId: number, presets: string[] | null) =>
  api.patch(`/api/v2/admin/users/${userId}/image-perms`, { allowed_image_presets: presets }).then((r) => r.data)
```

`web/src/pages/admin/ImagePresetsDialog.tsx`:

```tsx
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { getImagePresetCatalog, setUserImagePresets, type AdminUserRow } from '../../api/adminImages'

export default function ImagePresetsDialog({ user, onClose }: { user: AdminUserRow; onClose: () => void }) {
  const qc = useQueryClient()
  const catalogQ = useQuery({ queryKey: ['admin', 'image-presets'], queryFn: getImagePresetCatalog })
  const [checked, setChecked] = useState<Set<string>>(new Set(user.effective_image_presets ?? []))
  const save = useMutation({
    mutationFn: (presets: string[] | null) => setUserImagePresets(user.id, presets),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['admin', 'users'] }); onClose() },
  })
  const toggle = (key: string) => setChecked((prev) => {
    const next = new Set(prev)
    if (next.has(key)) next.delete(key); else next.add(key)
    return next
  })

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ background: 'rgba(0,0,0,0.45)' }} onClick={onClose}>
      <div className="w-full max-w-md rounded-2xl p-5" onClick={(e) => e.stopPropagation()}
        style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}>
        <h2 className="text-base font-bold mb-1" style={{ color: 'var(--text)' }}>Görsel modelleri — {user.username}</h2>
        <p className="text-xs mb-4" style={{ color: 'var(--text-3)' }}>
          Bu kullanıcının hangi görsel modellerini kullanabileceğini belirler. Hassas modeller varsayılan olarak kapalıdır.
        </p>
        {catalogQ.isLoading && <div className="text-sm" style={{ color: 'var(--text-3)' }}>Yükleniyor…</div>}
        <div className="flex flex-col gap-2 mb-4">
          {(catalogQ.data ?? []).map((p) => (
            <label key={p.key} className="flex items-center gap-2 text-sm cursor-pointer" style={{ color: 'var(--text)' }}>
              <input type="checkbox" checked={checked.has(p.key)} onChange={() => toggle(p.key)} />
              <span>{p.label}</span>
              {p.sensitive && (
                <span className="text-[10px] px-1.5 py-0.5 rounded-full"
                  style={{ background: 'color-mix(in srgb, var(--error) 15%, transparent)', color: 'var(--error)' }}>
                  hassas
                </span>
              )}
            </label>
          ))}
        </div>
        {save.isError && <div className="text-xs mb-2" style={{ color: 'var(--error)' }}>Kaydedilemedi.</div>}
        <div className="flex items-center justify-between gap-2">
          <button className="text-xs px-3 py-1.5 rounded-lg" style={{ color: 'var(--text-2)', background: 'var(--surface-2)' }}
            disabled={save.isPending} onClick={() => save.mutate(null)}>
            Varsayılana dön
          </button>
          <div className="flex gap-2">
            <button className="text-xs px-3 py-1.5 rounded-lg" style={{ color: 'var(--text-2)' }} onClick={onClose}>İptal</button>
            <button className="text-xs px-3 py-1.5 rounded-lg font-semibold"
              style={{ background: 'var(--accent)', color: '#fff' }}
              disabled={save.isPending} onClick={() => save.mutate([...checked])}>
              Kaydet
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
```

`web/src/pages/admin/UsersTab.tsx`:

1. Importlara ekle: `Boxes` (lucide listesine) ve
```tsx
import ImagePresetsDialog from './ImagePresetsDialog'
```
2. `UsersTab` içinde `const qc = ...` altına: `const [presetUser, setPresetUser] = useState<any | null>(null)`
3. Kullanıcı adı hücresini rozetli yap:
```tsx
                <td className="px-4 py-3 font-medium" style={{ color: 'var(--text)' }}>
                  {u.username}
                  {u.role !== 'admin' && u.can_generate_images && (
                    <div className="flex gap-1 flex-wrap mt-1">
                      {(u.effective_image_presets ?? []).map((k: string) => (
                        <span key={k} className="text-[10px] px-1.5 py-0.5 rounded-full font-normal"
                          style={{ background: 'var(--surface-2)', color: 'var(--text-3)' }}>{k}</span>
                      ))}
                      {(u.effective_image_presets ?? []).length === 0 && (
                        <span className="text-[10px] font-normal" style={{ color: 'var(--error)' }}>model yok</span>
                      )}
                    </div>
                  )}
                </td>
```
4. `Flame/Snowflake` düğmesinin hemen altına (aynı `<>...</>` içinde):
```tsx
                        <ActionBtn icon={<Boxes size={14} />} title="Görsel modelleri"
                          onClick={() => setPresetUser(u)} />
```
5. Bileşenin dönüş `</div>`'inden hemen önce:
```tsx
      {presetUser && <ImagePresetsDialog user={presetUser} onClose={() => setPresetUser(null)} />}
```

`web/src/api/images.ts` — `PresetInfo`'ya `sensitive?: boolean` ekle:
```ts
export interface PresetInfo {
  key: PresetKey; label: string; description: string; aspects: Aspect[]
  supports_negative: boolean; available_qualities: Quality[]; missing: string[]; sensitive?: boolean
}
```

`web/src/pages/StudioPage.tsx` — `isError` erken dönüşünden hemen sonra (`const current = ...` satırından önce) ekle:
```tsx
  if (info && info.presets.length === 0) {
    return <div className="p-6 text-sm" style={{ color: 'var(--text-2)' }}>
      Hiçbir model için izniniz yok, yöneticinizden isteyin.
    </div>
  }
```
(Önce `StudioPage.tsx` içinde bu noktadan sonra hook çağrısı olmadığını doğrula: `isError` erken dönüşü zaten aynı konumda.)

- [ ] **Step 2: Build to verify**

Run: `cd web && npm run build`
Expected: `tsc` ve `vite build` hatasız biter. (`Boxes` ikonu yoksa `lucide-react` içinden `SlidersHorizontal` kullan.)

- [ ] **Step 3: Elle doğrula (Browser pane)**

`docker compose up -d --build` Task 12'de yapılır; burada yalnızca derleme zorunlu. Dev sunucusu varsa Admin → Kullanıcılar'da "Modeller" düğmesinin pencereyi açtığını, onay kutularının kullanıcının etkin kümesini yansıttığını ve "Varsayılana dön"/"Kaydet"in listeyi güncellediğini gözle.

---

### Task 6: Önizleme (`preview`) üretimi ve önbelleği

**Files:**
- Modify: `server/services/image_store.py`
- Test: `tests/test_image_store.py` (ekleme)

**Interfaces:**
- Produces:
  - `image_store.PREVIEW_EDGE = 1024`
  - `image_store.ensure_preview(rel_png: str) -> Path` — `<job>.preview.webp` (en uzun kenar ≤ 1024, WebP q≈80, büyütme yok); varsa yeniden üretmez; `images` kökü dışındaki yol için `ValueError`.
  - `image_store.delete(*rels)` artık `.png` ile birlikte `<job>.preview.webp`'i de siler.

- [ ] **Step 1: Write the failing tests**

`tests/test_image_store.py` sonuna ekle (dosya zaten `image_store`, `Image`, `io` import ediyorsa tekrar etme):

```python
import io

import pytest
from PIL import Image

from server.services import image_store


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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_image_store.py -v`
Expected: FAIL — `AttributeError: module 'server.services.image_store' has no attribute 'ensure_preview'`.

- [ ] **Step 3: Implement**

`server/services/image_store.py`: `THUMB_EDGE = 384` altına `PREVIEW_EDGE = 1024` ekle; `resolve`'dan sonra `ensure_preview` ekle; `delete`'i güncelle:

```python
PREVIEW_EDGE = 1024
```

```python
def ensure_preview(rel_png: str) -> Path:
    """Dis istemciler icin hafif onizleme (<job>.preview.webp). Ilk istekte uretilir, sonra onbellekten gelir."""
    src = resolve(rel_png)
    dst = src.with_suffix(".preview.webp")
    if dst.exists():
        return dst
    with Image.open(src) as im:
        small = im.convert("RGB")
        small.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE))
        tmp = dst.with_name(dst.name + ".tmp")
        small.save(tmp, "WEBP", quality=80, method=4)
    tmp.replace(dst)
    return dst
```

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_image_store.py -v`
Expected: PASS.

---

### Task 7: Dış görsel API'si (`images_api`)

**Files:**
- Create: `server/routers/images_api.py`
- Modify: `server/config.py` (`IMAGE_API_MAX_ACTIVE`)
- Modify: `server/main.py` (router kaydı)
- Test: `tests/test_images_api.py` (yeni)

**Interfaces:**
- Consumes: `current_user_by_api_key(provided, db) -> (User, ApiKey) | None` (`server/routers/api_keys.py`), `_extract_bearer(request)` (`ollama_openai`), `images.get_comfy`, `images._own_row`, `images.job_dict`, `PresetIn/QualityIn/AspectIn`, `image_perms.can_use_preset/can_generate/can_nsfw`, `image_store.ensure_preview`, `image_jobs.enqueue/cancel/progress`, `audit`.
- Produces (uç önek `/api/v2/openai/v1/images`):
  - `POST /generations` → `wait=false`: `{"id","status":"queued"}`; `wait=true`: biterse `{"id","status":"done","seed","preset","width","height","title","url","preview_url"[,"preview_b64"]}`, hata/iptalde `{"id","status":"error"|"cancelled","error"}`, süre dolarsa `{"id","status":"running"}`. `wait` hem gövde alanı hem `?wait=` sorgu parametresi (sorgu önceliklidir).
  - `GET /jobs/{id}`, `POST /jobs/{id}/cancel`, `GET /{id}/file?variant=full|preview|thumb`.
  - `images_api.key_delivery(scopes: str | None) -> str | None`, modül düzeyi `_POLL_S`, `_active: dict[int, set[str]]`.
  - `url` / `preview_url` **göreli** yoldur (`/api/v2/openai/v1/images/{id}/file[?variant=preview]`); istemci kendi taban adresini ekler.

- [ ] **Step 1: Write the failing tests**

`tests/test_images_api.py`:

```python
import asyncio
import base64
import io
import secrets

import httpx
import pytest
from PIL import Image
from sqlalchemy import select

from server import config, database
from server.database import ApiKey, AuditLog, GeneratedImage, User
from server.main import app
from server.routers import images as images_router
from server.routers import images_api
from server.routers.api_keys import _hash_key
from server.services import image_jobs, image_pipeline, image_store

GEN = "/api/v2/openai/v1/images/generations"


def big_png(w=2000, h=1000):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (10, 120, 200)).save(buf, "PNG")
    return buf.getvalue()


class Comfy:
    def __init__(self, healthy=True):
        self.healthy = healthy

    async def health(self):
        return self.healthy


def ok_pipeline(preset="zimage"):
    async def fake_run(spec, *, comfy, on_stage, should_free):
        return image_pipeline.JobResult(preset=preset, quality=spec.quality, title="Kedi",
                                        final_prompt="a cat", negative="", seed=7, width=2000,
                                        height=1000, workflow={}, png=big_png())
    return fake_run


async def slow_pipeline(spec, *, comfy, on_stage, should_free):
    await asyncio.sleep(30)


@pytest.fixture(autouse=True)
async def _env(monkeypatch):
    image_jobs._reset_for_tests()
    images_api._active.clear()
    monkeypatch.setattr(image_jobs, "comfy_factory", lambda: object())
    monkeypatch.setattr(images_api, "_POLL_S", 0.02)
    app.dependency_overrides[images_router.get_comfy] = lambda: Comfy()
    yield
    app.dependency_overrides.clear()
    await image_jobs.stop()
    image_jobs._reset_for_tests()


async def make_key(*, scopes="", gen=True, role="user", presets=None, revoked=False):
    raw = "loc_" + secrets.token_urlsafe(24)
    async with database.async_session_maker() as s:
        u = User(username="u" + secrets.token_hex(4), pass_hash="x", role=role,
                 can_generate_images=gen, allowed_image_presets=presets)
        s.add(u)
        await s.flush()
        k = ApiKey(user_id=u.id, name="ci-key", key_hash=_hash_key(raw), scopes=scopes, revoked=revoked)
        s.add(k)
        await s.commit()
        return raw, u, k


def client(raw=None):
    headers = {"Authorization": f"Bearer {raw}"} if raw else {}
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", headers=headers)


# --- kimlik / scope / izin ----------------------------------------------------

async def test_missing_invalid_and_revoked_key_are_401():
    raw_revoked, *_ = await make_key(revoked=True)
    async with client() as c:
        assert (await c.post(GEN, json={"prompt": "x"})).status_code == 401
    async with client("loc_yok") as c:
        assert (await c.post(GEN, json={"prompt": "x"})).status_code == 401
    async with client(raw_revoked) as c:
        assert (await c.post(GEN, json={"prompt": "x"})).status_code == 401


@pytest.mark.parametrize("scopes,status", [("", 200), ("images", 200), ("images:file", 200),
                                           ("images:inline", 200), ("chat", 403), ("read,write", 403)])
async def test_scope_matrix(scopes, status):
    raw, *_ = await make_key(scopes=scopes)
    async with client(raw) as c:
        assert (await c.post(GEN, json={"prompt": "x"})).status_code == status


def test_key_delivery_resolution():
    assert images_api.key_delivery("") == "both"
    assert images_api.key_delivery(None) == "both"
    assert images_api.key_delivery("images") == "both"
    assert images_api.key_delivery("images:file") == "file"
    assert images_api.key_delivery("chat, images:inline") == "inline"
    assert images_api.key_delivery("chat") is None


async def test_user_without_image_flag_is_403_but_admin_is_ok():
    raw, *_ = await make_key(gen=False)
    admin_raw, *_ = await make_key(gen=False, role="admin")
    async with client(raw) as c:
        assert (await c.post(GEN, json={"prompt": "x"})).status_code == 403
    async with client(admin_raw) as c:
        assert (await c.post(GEN, json={"prompt": "x"})).status_code == 200


async def test_unapproved_preset_is_403_until_granted():
    raw, *_ = await make_key()
    async with client(raw) as c:
        r = await c.post(GEN, json={"prompt": "x", "preset": "chroma"})
        assert r.status_code == 403 and r.json()["detail"] == "Bu model için izniniz yok"
    granted, *_ = await make_key(presets="chroma")
    async with client(granted) as c:
        assert (await c.post(GEN, json={"prompt": "x", "preset": "chroma"})).status_code == 200


async def test_comfy_offline_is_503():
    app.dependency_overrides[images_router.get_comfy] = lambda: Comfy(False)
    raw, *_ = await make_key()
    async with client(raw) as c:
        r = await c.post(GEN, json={"prompt": "x"})
    assert r.status_code == 503 and r.json()["detail"] == "Görsel motoru (ComfyUI) çalışmıyor"


# --- uretim / teslim ------------------------------------------------------------

async def test_wait_false_returns_queued_id_and_audits_without_leaking_key(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    raw, u, _k = await make_key(scopes="images")
    async with client(raw) as c:
        r = await c.post(GEN, json={"prompt": "kedi", "preset": "zimage"})
    body = r.json()
    assert r.status_code == 200 and body["status"] == "queued" and len(body["id"]) == 32
    async with database.async_session_maker() as s:
        log = (await s.execute(select(AuditLog).where(AuditLog.action == "image_api_job"))).scalar_one()
        row = await s.get(GeneratedImage, body["id"])
    assert log.username == u.username and "ci-key" in log.detail and "preset=zimage" in log.detail
    assert raw not in log.detail
    assert row.chat_id is None and row.user_id == u.id


async def test_wait_true_done_with_inline_preview(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", ok_pipeline())
    await image_jobs.start()
    raw, *_ = await make_key(scopes="images")
    async with client(raw) as c:
        r = await c.post(GEN, json={"prompt": "kedi", "wait": True, "wait_timeout_s": 10})
    b = r.json()
    assert r.status_code == 200 and b["status"] == "done"
    assert (b["seed"], b["preset"], b["title"], b["width"], b["height"]) == (7, "zimage", "Kedi", 2000, 1000)
    assert b["url"] == f"/api/v2/openai/v1/images/{b['id']}/file"
    assert b["preview_url"] == b["url"] + "?variant=preview"
    with Image.open(io.BytesIO(base64.b64decode(b["preview_b64"]))) as im:
        assert im.format == "WEBP" and max(im.size) <= 1024


async def test_wait_query_param_overrides_body(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", ok_pipeline())
    await image_jobs.start()
    raw, *_ = await make_key()
    async with client(raw) as c:
        r = await c.post(GEN + "?wait=true", json={"prompt": "kedi", "wait_timeout_s": 10})
    assert r.json()["status"] == "done"


@pytest.mark.parametrize("scopes,delivery,has_preview", [
    ("images:file", None, False),
    ("images:file", "inline", True),
    ("images:inline", None, True),
    ("images:inline", "file", False),
    ("images", "both", True),
])
async def test_delivery_profile(monkeypatch, scopes, delivery, has_preview):
    monkeypatch.setattr(image_jobs, "run_pipeline", ok_pipeline())
    await image_jobs.start()
    raw, *_ = await make_key(scopes=scopes)
    body = {"prompt": "kedi", "wait": True, "wait_timeout_s": 10}
    if delivery:
        body["delivery"] = delivery
    async with client(raw) as c:
        b = (await c.post(GEN, json=body)).json()
    assert b["status"] == "done" and b["url"] and ("preview_b64" in b) is has_preview


async def test_wait_timeout_returns_running_not_error(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    await image_jobs.start()
    raw, *_ = await make_key()
    async with client(raw) as c:
        r = await c.post(GEN, json={"prompt": "kedi", "wait": True, "wait_timeout_s": 1})
    assert r.status_code == 200
    assert r.json()["status"] == "running" and len(r.json()["id"]) == 32


async def test_pipeline_error_is_reported_in_body(monkeypatch):
    async def boom(spec, *, comfy, on_stage, should_free):
        raise image_pipeline.Blocked()

    monkeypatch.setattr(image_jobs, "run_pipeline", boom)
    await image_jobs.start()
    raw, *_ = await make_key()
    async with client(raw) as c:
        b = (await c.post(GEN, json={"prompt": "x", "wait": True, "wait_timeout_s": 10})).json()
    assert b["status"] == "error" and "engellendi" in b["error"]


async def test_active_job_limit_is_per_key_and_returns_429(monkeypatch):
    monkeypatch.setattr(config, "IMAGE_API_MAX_ACTIVE", 1)
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    await image_jobs.start()
    raw, *_ = await make_key()
    other, *_ = await make_key()
    async with client(raw) as c:
        assert (await c.post(GEN, json={"prompt": "a"})).status_code == 200
        r = await c.post(GEN, json={"prompt": "b"})
        assert r.status_code == 429 and r.headers["retry-after"] == "30"
    async with client(other) as c:
        assert (await c.post(GEN, json={"prompt": "c"})).status_code == 200


# --- isler / dosyalar -------------------------------------------------------------

async def test_job_ownership_404_and_admin_sees_all(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    raw, *_ = await make_key()
    other, *_ = await make_key()
    admin_raw, *_ = await make_key(role="admin")
    async with client(raw) as c:
        jid = (await c.post(GEN, json={"prompt": "kedi"})).json()["id"]
        assert (await c.get(f"/api/v2/openai/v1/images/jobs/{jid}")).status_code == 200
    async with client(other) as c:
        assert (await c.get(f"/api/v2/openai/v1/images/jobs/{jid}")).status_code == 404
        assert (await c.post(f"/api/v2/openai/v1/images/jobs/{jid}/cancel")).status_code == 404
    async with client(admin_raw) as c:
        r = await c.get(f"/api/v2/openai/v1/images/jobs/{jid}")
        assert r.status_code == 200 and r.json()["id"] == jid


async def test_cancel_endpoint(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    await image_jobs.start()
    raw, *_ = await make_key()
    async with client(raw) as c:
        jid = (await c.post(GEN, json={"prompt": "kedi"})).json()["id"]
        r = await c.post(f"/api/v2/openai/v1/images/jobs/{jid}/cancel")
    assert r.status_code == 200 and r.json() == {"cancelled": True}


async def test_file_variants_and_preview_cache(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", ok_pipeline())
    await image_jobs.start()
    raw, *_ = await make_key()
    base = "/api/v2/openai/v1/images"
    async with client(raw) as c:
        jid = (await c.post(GEN, json={"prompt": "kedi", "wait": True, "wait_timeout_s": 10,
                                       "delivery": "file"})).json()["id"]
        full = await c.get(f"{base}/{jid}/file")
        prev = await c.get(f"{base}/{jid}/file?variant=preview")
        thumb = await c.get(f"{base}/{jid}/file?variant=thumb")
        bad = await c.get(f"{base}/{jid}/file?variant=bogus")
    assert full.headers["content-type"] == "image/png" and Image.open(io.BytesIO(full.content)).size == (2000, 1000)
    assert prev.headers["content-type"] == "image/webp"
    assert max(Image.open(io.BytesIO(prev.content)).size) == 1024
    assert thumb.headers["content-type"] == "image/webp" and max(Image.open(io.BytesIO(thumb.content)).size) <= 384
    assert bad.status_code == 422
    async with database.async_session_maker() as s:
        row = await s.get(GeneratedImage, jid)
    assert image_store.resolve(row.file_path).with_suffix(".preview.webp").exists()


async def test_file_of_unfinished_job_is_404(monkeypatch):
    monkeypatch.setattr(image_jobs, "run_pipeline", slow_pipeline)
    raw, *_ = await make_key()
    async with client(raw) as c:
        jid = (await c.post(GEN, json={"prompt": "kedi"})).json()["id"]
        assert (await c.get(f"/api/v2/openai/v1/images/{jid}/file")).status_code == 404


async def test_invalid_body_is_422():
    raw, *_ = await make_key()
    async with client(raw) as c:
        assert (await c.post(GEN, json={"prompt": ""})).status_code == 422
        assert (await c.post(GEN, json={"prompt": "x", "n": 2})).status_code == 422
        assert (await c.post(GEN, json={"prompt": "x", "preset": "dalle"})).status_code == 422
        assert (await c.post(GEN, json={"prompt": "x", "wait_timeout_s": 5000})).status_code == 422
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_images_api.py -v`
Expected: FAIL — `ImportError: cannot import name 'images_api' from 'server.routers'`.

- [ ] **Step 3: Implement**

`server/config.py` — `IMAGE_GEN_ENABLED` satırının altına:
```python
# Dis API (images_api): API anahtari basina ayni anda aktif (kuyrukta+calisan) is siniri.
IMAGE_API_MAX_ACTIVE = int(os.getenv("IMAGE_API_MAX_ACTIVE", "3"))
```

`server/routers/images_api.py`:

```python
"""Gorsel uretim API'si: dis istemciler (CLI ajanlar, OpenCode, MCP) icin API anahtariyla giris kapisi.

Ayni kuyruk ve pipeline kullanilir (image_jobs); yalnizca kimlik ve teslim bicimi farklidir.
Dosyayi istemcinin diskine SUNUCU yazmaz: istemci /file ucundan indirir.
"""
import asyncio
import base64
import logging
from dataclasses import dataclass
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, database
from ..auth_v2 import audit
from ..database import ApiKey, GeneratedImage, User, get_session
from ..services import image_jobs, image_store
from ..services.comfy_client import ComfyClient
from ..services.image_perms import can_generate, can_nsfw, can_use_preset
from .api_keys import current_user_by_api_key
from .images import AspectIn, PresetIn, QualityIn, _own_row, get_comfy, job_dict
from .ollama_openai import _extract_bearer

log = logging.getLogger(__name__)

PREFIX = "/api/v2/openai/v1/images"
router = APIRouter(prefix=PREFIX, tags=["images_api"])

DELIVERIES = ("file", "inline", "both")
_TERMINAL = ("done", "error", "cancelled")
_POLL_S = 0.5                       # testlerde kucultulur
_active: dict[int, set[str]] = {}   # api_key.id -> aktif is id'leri (bellek; yeniden baslatmada init_db isleri kapatir)


@dataclass
class ApiCtx:
    user: User
    key: ApiKey
    delivery: str


def key_delivery(scopes: str | None) -> str | None:
    """Anahtarin scope'undan varsayilan teslim profili; None = bu anahtar gorsel uclarina erisemez."""
    if not scopes or not scopes.strip():
        return "both"                                  # bos = tam erisim
    allowed = {s.strip().lower() for s in scopes.split(",") if s.strip()}
    for d in DELIVERIES:
        if f"images:{d}" in allowed:
            return d
    if "images" in allowed:
        return "both"
    return None


async def api_ctx(request: Request, db: AsyncSession = Depends(get_session)) -> ApiCtx:
    if not config.IMAGE_GEN_ENABLED:
        raise HTTPException(status_code=503, detail="Görsel üretim kapalı")
    found = await current_user_by_api_key(_extract_bearer(request), db)
    if found is None:
        raise HTTPException(status_code=401, detail="Geçersiz API anahtarı.",
                            headers={"WWW-Authenticate": "Bearer"})
    user, key = found
    delivery = key_delivery(key.scopes)
    if delivery is None:
        raise HTTPException(status_code=403, detail="Bu API anahtarının görsel üretim kapsamı yok")
    if not can_generate(user):
        raise HTTPException(status_code=403, detail="Görsel üretim yetkiniz yok")
    return ApiCtx(user=user, key=key, delivery=delivery)


class GenerationIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)
    preset: PresetIn = "auto"
    quality: QualityIn = "quality"
    aspect: AspectIn | None = None
    seed: int | None = Field(None, ge=0, le=2**32 - 1)
    skip_craft: bool = False
    negative: str | None = Field(None, max_length=2000)
    delivery: Literal["file", "inline", "both"] | None = None
    wait: bool = False
    wait_timeout_s: int = Field(600, ge=1, le=900)
    n: Literal[1] = 1


async def _active_count(db: AsyncSession, key_id: int) -> int:
    ids = _active.get(key_id)
    if not ids:
        return 0
    rows = (await db.execute(
        select(GeneratedImage.id).where(GeneratedImage.id.in_(ids),
                                        GeneratedImage.status.in_(("queued", "running")))
    )).scalars().all()
    _active[key_id] = set(rows)
    return len(rows)


async def _wait_done(job_id: str, timeout_s: int) -> GeneratedImage | None:
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout_s
    while True:
        async with database.async_session_maker() as s:
            row = await s.get(GeneratedImage, job_id)
        if row is None or row.status in _TERMINAL or loop.time() >= end:
            return row
        await asyncio.sleep(_POLL_S)


def _urls(job_id: str) -> tuple[str, str]:
    url = f"{PREFIX}/{job_id}/file"
    return url, f"{url}?variant=preview"


async def _result(row: GeneratedImage | None, delivery: str) -> dict:
    if row is None:
        raise HTTPException(status_code=404, detail="Görsel bulunamadı")
    if row.status in ("queued", "running"):
        return {"id": row.id, "status": "running"}
    if row.status != "done":
        return {"id": row.id, "status": row.status, "error": row.error}
    url, preview_url = _urls(row.id)
    out = {"id": row.id, "status": "done", "seed": row.seed, "preset": row.preset,
           "width": row.width, "height": row.height, "title": row.title,
           "url": url, "preview_url": preview_url}
    if delivery in ("inline", "both") and row.file_path:
        try:
            path = await asyncio.to_thread(image_store.ensure_preview, row.file_path)
            out["preview_b64"] = base64.b64encode(path.read_bytes()).decode("ascii")
        except (ValueError, OSError):
            log.warning("Onizleme uretilemedi: %s", row.id, exc_info=True)
    return out


@router.post("/generations")
async def generate(body: GenerationIn, wait: bool | None = Query(None),
                   ctx: ApiCtx = Depends(api_ctx), comfy: ComfyClient = Depends(get_comfy),
                   db: AsyncSession = Depends(get_session)):
    user = ctx.user
    if not can_use_preset(user, body.preset):
        raise HTTPException(status_code=403, detail="Bu model için izniniz yok")
    try:
        healthy = await comfy.health()
    except Exception:  # noqa: BLE001
        healthy = False
    if not healthy:
        raise HTTPException(status_code=503, detail="Görsel motoru (ComfyUI) çalışmıyor")
    if await _active_count(db, ctx.key.id) >= config.IMAGE_API_MAX_ACTIVE:
        raise HTTPException(status_code=429, detail="Eşzamanlı görsel işi sınırına ulaşıldı",
                            headers={"Retry-After": "30"})
    job_id = await image_jobs.enqueue(
        user_id=user.id, request=body.prompt, preset=body.preset, quality=body.quality,
        aspect=body.aspect, seed=body.seed, allow_nsfw=can_nsfw(user),
        skip_craft=body.skip_craft, negative=body.negative, chat_id=None,
    )
    _active.setdefault(ctx.key.id, set()).add(job_id)
    try:
        await audit("image_api_job", user_id=user.id, username=user.username,
                    detail=f"key={ctx.key.name} preset={body.preset}")
    except Exception:  # noqa: BLE001
        log.warning("Audit 'image_api_job' basarisiz", exc_info=True)
    do_wait = body.wait if wait is None else wait
    if not do_wait:
        return {"id": job_id, "status": "queued"}
    row = await _wait_done(job_id, body.wait_timeout_s)
    return await _result(row, body.delivery or ctx.delivery)


@router.get("/jobs/{image_id}")
async def get_job(image_id: str, ctx: ApiCtx = Depends(api_ctx), db: AsyncSession = Depends(get_session)):
    row = await _own_row(image_id, ctx.user, db)
    prog = image_jobs.progress(image_id) or {}
    out = {**job_dict(row), "stage": prog.get("stage"), "progress": prog.get("progress")}
    if row.status == "done":
        out["url"], out["preview_url"] = _urls(row.id)
    return out


@router.post("/jobs/{image_id}/cancel")
async def cancel_job(image_id: str, ctx: ApiCtx = Depends(api_ctx), db: AsyncSession = Depends(get_session)):
    await _own_row(image_id, ctx.user, db)
    return {"cancelled": await image_jobs.cancel(image_id)}


@router.get("/{image_id}/file")
async def image_file(image_id: str, variant: Literal["full", "preview", "thumb"] = "full",
                     ctx: ApiCtx = Depends(api_ctx), db: AsyncSession = Depends(get_session)):
    row = await _own_row(image_id, ctx.user, db)
    if row.status != "done" or not row.file_path:
        raise HTTPException(status_code=404, detail="Dosya yok")
    try:
        if variant == "full":
            path, media = image_store.resolve(row.file_path), "image/png"
        elif variant == "thumb":
            if not row.thumb_path:
                raise HTTPException(status_code=404, detail="Dosya yok")
            path, media = image_store.resolve(row.thumb_path), "image/webp"
        else:
            path, media = await asyncio.to_thread(image_store.ensure_preview, row.file_path), "image/webp"
    except (ValueError, OSError):
        raise HTTPException(status_code=404, detail="Dosya yok")
    if not path.exists():
        raise HTTPException(status_code=404, detail="Dosya yok")
    return FileResponse(path, media_type=media, headers={"Cache-Control": "private, max-age=86400"})
```

`server/main.py`:
- import: `from .routers import images_api as images_api_router` (`images as images_router` satırının altına)
- kayıt: `app.include_router(images_router.router)` satırının altına `app.include_router(images_api_router.router)`

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_images_api.py -v`
Expected: PASS (hepsi; `wait_timeout` ve limit testleri ~1-2 sn sürer).

---

### Task 8: MCP aracı `generate_image`

**Files:**
- Create: `mcp/image_client.py`
- Modify: `mcp/ollama_mcp.py`
- Test: `tests/test_mcp_image_client.py` (yeni)

**Interfaces:**
- Consumes: Task 7 uçları (`POST …/generations` gövde: `prompt, preset, quality, aspect?, delivery?, wait:true, wait_timeout_s`).
- Produces:
  - `image_client.slugify(text, max_len=48) -> str`, `save_roots() -> list[Path]`, `safe_save_dir(save_dir: str) -> Path` (`ValueError` fırlatır), `write_unique(directory: Path, slug: str, seed, data: bytes) -> Path`, `ImageResult(text: str, preview: bytes | None, saved_path: Path | None)`, `async generate(prompt, *, preset="auto", aspect=None, quality="quality", delivery=None, save_dir=None, transport=None) -> ImageResult`.
  - Ortam: `LOCALAGENT_API_BASE` (varsayılan `http://127.0.0.1:9000`), `LOCALAGENT_API_KEY`, `IMAGE_SAVE_ROOTS`.
  - FastMCP aracı `generate_image(prompt, preset="auto", aspect=None, quality="quality", delivery=None, save_dir=None)` → `[metin, (varsa) Image(webp)]`.

- [ ] **Step 1: Write the failing tests**

`tests/test_mcp_image_client.py`:

```python
import base64
import io
import json
import os
import sys
from pathlib import Path

import httpx
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "mcp"))
import image_client  # noqa: E402


def webp_b64():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8)).save(buf, "WEBP")
    return base64.b64encode(buf.getvalue()).decode()


def done_body(**kw):
    b = {"id": "j" * 32, "status": "done", "seed": 7, "preset": "zimage", "width": 1024, "height": 1024,
         "title": "Kedi", "url": "/api/v2/openai/v1/images/" + "j" * 32 + "/file",
         "preview_url": "/api/v2/openai/v1/images/" + "j" * 32 + "/file?variant=preview"}
    b.update(kw)
    return b


def make_transport(gen_response, png=b"PNGDATA", seen=None):
    def handler(request: httpx.Request):
        if seen is not None:
            seen.append(request)
        if request.method == "POST":
            return httpx.Response(200, json=gen_response) if isinstance(gen_response, dict) \
                else gen_response
        return httpx.Response(200, content=png)
    return httpx.MockTransport(handler)


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAGENT_API_BASE", "http://srv:9000/")
    monkeypatch.setenv("LOCALAGENT_API_KEY", "loc_secret")
    monkeypatch.delenv("IMAGE_SAVE_ROOTS", raising=False)


def test_slugify():
    assert image_client.slugify("Yağmurlu İstanbul Sokağı!") == "yagmurlu-istanbul-sokagi"
    assert image_client.slugify("../../etc/passwd") == "etc-passwd"
    assert image_client.slugify("???") == "image"
    s = image_client.slugify("a" * 200)
    assert len(s) == 48 and set(s) <= set("abcdefghijklmnopqrstuvwxyz0123456789-")


def test_save_dir_is_disabled_without_roots():
    with pytest.raises(ValueError):
        image_client.safe_save_dir("images")


def test_safe_save_dir_allows_inside_and_rejects_outside(monkeypatch, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    monkeypatch.setenv("IMAGE_SAVE_ROOTS", str(root) + os.pathsep + str(tmp_path / "other"))
    assert image_client.safe_save_dir("images") == (root / "images").resolve()
    assert image_client.safe_save_dir(str(root / "a" / "b")) == (root / "a" / "b").resolve()
    for bad in ("../escape", str(tmp_path / "outside"), "images/../../escape"):
        with pytest.raises(ValueError):
            image_client.safe_save_dir(bad)


def test_write_unique_never_overwrites(tmp_path):
    d = tmp_path / "out"
    a = image_client.write_unique(d, "kedi", 7, b"1")
    b = image_client.write_unique(d, "kedi", 7, b"2")
    c = image_client.write_unique(d, "kedi", 7, b"3")
    assert [p.name for p in (a, b, c)] == ["kedi-7.png", "kedi-7-2.png", "kedi-7-3.png"]
    assert a.read_bytes() == b"1" and b.read_bytes() == b"2"


async def test_not_configured(monkeypatch):
    monkeypatch.delenv("LOCALAGENT_API_KEY")
    r = await image_client.generate("kedi")
    assert r.preview is None and "yapılandırılmamış" in r.text


async def test_inline_returns_text_and_preview():
    seen = []
    r = await image_client.generate("kedi", preset="zimage", aspect="16:9",
                                    transport=make_transport(done_body(preview_b64=webp_b64()), seen=seen))
    req = seen[0]
    assert str(req.url) == "http://srv:9000/api/v2/openai/v1/images/generations"
    assert req.headers["authorization"] == "Bearer loc_secret"
    body = json.loads(req.content)
    assert body["prompt"] == "kedi" and body["preset"] == "zimage" and body["aspect"] == "16:9"
    assert body["wait"] is True and "delivery" not in body
    assert r.preview and r.saved_path is None
    assert "http://srv:9000/api/v2/openai/v1/images/" in r.text and "seed" in r.text.lower()


async def test_file_profile_has_no_preview():
    r = await image_client.generate("kedi", delivery="file", transport=make_transport(done_body()))
    assert r.preview is None and "/file" in r.text


async def test_save_dir_writes_file_and_text_has_path(monkeypatch, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    monkeypatch.setenv("IMAGE_SAVE_ROOTS", str(root))
    t = make_transport(done_body(), png=b"PNGDATA")
    r1 = await image_client.generate("Yağmurlu sokak", save_dir="images", transport=t)
    r2 = await image_client.generate("Yağmurlu sokak", save_dir="images", transport=t)
    assert r1.saved_path.name == "yagmurlu-sokak-7.png" and r2.saved_path.name == "yagmurlu-sokak-7-2.png"
    assert r1.saved_path.read_bytes() == b"PNGDATA" and str(r1.saved_path) in r1.text


async def test_forbidden_save_dir_generates_and_writes_nothing(tmp_path):
    seen = []
    r = await image_client.generate("kedi", save_dir=str(tmp_path), transport=make_transport(done_body(), seen=seen))
    assert "Hata" in r.text and seen == []     # roots bos -> istek bile atilmaz


async def test_http_errors_become_text():
    r = await image_client.generate("kedi", transport=make_transport(
        httpx.Response(403, json={"detail": "Bu model için izniniz yok"})))
    assert "403" in r.text and "Bu model için izniniz yok" in r.text and r.preview is None
    r = await image_client.generate("kedi", transport=make_transport(
        httpx.Response(503, json={"detail": "Görsel motoru (ComfyUI) çalışmıyor"})))
    assert "Görsel motoru (ComfyUI) çalışmıyor" in r.text


async def test_running_and_error_status():
    r = await image_client.generate("kedi", transport=make_transport({"id": "abc", "status": "running"}))
    assert "abc" in r.text and r.preview is None
    r = await image_client.generate("kedi", transport=make_transport(
        {"id": "abc", "status": "error", "error": "Bu istek engellendi"}))
    assert "Bu istek engellendi" in r.text


async def test_mcp_tool_returns_text_then_image(monkeypatch):
    import ollama_mcp  # noqa: E402  (FastMCP kayit modulu)

    async def fake_generate(prompt, **kw):
        return image_client.ImageResult("hazir", base64.b64decode(webp_b64()), None)

    monkeypatch.setattr(image_client, "generate", fake_generate)
    res = await ollama_mcp.mcp.call_tool("generate_image", {"prompt": "kedi"})
    blocks = res[0] if isinstance(res, tuple) else res     # SDK surumune gore (icerik, yapisal) olabilir
    assert [b.type for b in blocks] == ["text", "image"]
    assert blocks[0].text == "hazir" and blocks[1].mimeType == "image/webp"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_mcp_image_client.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'image_client'`.

- [ ] **Step 3: Implement**

`mcp/image_client.py`:

```python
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
            data = r.json()
            status = data.get("status")
            if status == "running":
                return ImageResult(f"Görsel hâlâ üretiliyor (iş {data.get('id')}); "
                                   f"{base}{API_PREFIX}/jobs/{data.get('id')} ile durumu sorgulayın.")
            if status != "done":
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
    preview = base64.b64decode(data["preview_b64"]) if data.get("preview_b64") else None
    return ImageResult("\n".join(lines), preview, saved)
```

`mcp/ollama_mcp.py`:

1. Import: `from mcp.server.fastmcp import FastMCP` → `from mcp.server.fastmcp import FastMCP, Image` ve `import httpx` satırından sonra `import image_client` (script klasörü `sys.path[0]` olduğundan kardeş modül bulunur).
2. Dosya başındaki araç listesine satır: `  * generate_image  → yerel ComfyUI ile gorsel uretir (LOCALAGENT_API_KEY gerekir)`; ortam değişkenlerine: `LOCALAGENT_API_BASE / LOCALAGENT_API_KEY / IMAGE_SAVE_ROOTS`.
3. `modelleri_listele` aracından sonra, `class _BearerGuard` öncesine ekle:
```python
@mcp.tool(structured_output=False)
async def generate_image(prompt: str, preset: str = "auto", aspect: str | None = None,
                         quality: str = "quality", delivery: str | None = None,
                         save_dir: str | None = None) -> list:
    """Yerel ComfyUI ile görsel üretir (Z-Image, Qwen-Image 2.1, Chroma…).

    prompt: görselin tarifi (istenen dilde; ayrı bir uzman model prompt'u yazar).
    preset: 'auto' (önerilen) ya da zimage/qwen/qwen21/qwen21u/chroma — izin yoksa hata döner.
    aspect: 1:1, 3:4, 4:3, 16:9, 9:16. quality: fast | quality | max.
    delivery: file | inline | both (boşsa API anahtarının profili).
    save_dir: yalnızca IMAGE_SAVE_ROOTS içindeki klasörlere yazılır; boşsa dosya yazılmaz.
    Dönüş: her zaman metin (URL, seed, preset); inline/both ise ek olarak önizleme görseli.
    """
    res = await image_client.generate(prompt, preset=preset, aspect=aspect, quality=quality,
                                      delivery=delivery, save_dir=save_dir)
    out: list = [res.text]
    if res.preview:
        out.append(Image(data=res.preview, format="webp"))
    return out
```
4. `/healthz` yanıtında `"tools": 8` → `"tools": 9`. `mcp/README.md` araç tablosuna Task 12'de satır eklenir.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_mcp_image_client.py -v`
Expected: PASS. (`call_tool` dönüş biçimi SDK sürümüne göre farklıysa yalnızca `blocks = …` çözümlemesini uyarla; araç kodunu değiştirme.)

---

### Task 9: `localagent-img` CLI ve ajan talimatı

**Files:**
- Create: `scripts/localagent-img.py`
- Create: `docs/agents-image-snippet.md`
- Test: `tests/test_localagent_img_cli.py` (yeni)

**Interfaces:**
- Consumes: Task 7 uçları.
- Produces: `main(argv=None, env=None) -> int` (`env` verilmezse `os.environ`); `slugify`, `write_unique` (CLI içinde, `mcp/image_client.py`'dekiyle aynı davranış — tek dosya olmak zorunda olduğundan kasıtlı kopya).
  Kullanım: `localagent-img "istem" [--preset auto] [--aspect 16:9] [--quality quality] [--out ./images] [--json]`. Başarıda stdout'a dosya yolu (`--json`: `{"path","id","seed","preset"}`). Çıkış kodları Global Constraints'teki gibi.

- [ ] **Step 1: Write the failing tests**

`tests/test_localagent_img_cli.py`:

```python
import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "localagent-img.py"
spec = importlib.util.spec_from_file_location("localagent_img", SCRIPT)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)

PNG = b"\x89PNG-fake-bytes"


class Handler(BaseHTTPRequestHandler):
    mode = "ok"
    posts: list = []

    def log_message(self, *a):
        pass

    def _send(self, code, payload, ctype="application/json"):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).posts.append((self.path, self.headers.get("Authorization"), body))
        m = type(self).mode
        if m == "forbidden":
            return self._send(403, {"detail": "Bu model için izniniz yok"})
        if m == "comfy_down":
            return self._send(503, {"detail": "Görsel motoru (ComfyUI) çalışmıyor"})
        if m == "running":
            return self._send(200, {"id": "job-123", "status": "running"})
        if m == "error":
            return self._send(200, {"id": "j", "status": "error", "error": "Bu istek engellendi"})
        self._send(200, {"id": "j" * 32, "status": "done", "seed": 7, "preset": "zimage",
                         "width": 8, "height": 8, "title": "Kedi",
                         "url": "/api/v2/openai/v1/images/" + "j" * 32 + "/file"})

    def do_GET(self):
        self._send(200, PNG, "image/png")


@pytest.fixture
def server():
    Handler.mode, Handler.posts = "ok", []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def env(base, key="loc_secret"):
    e = {"LOCALAGENT_API_BASE": base}
    if key:
        e["LOCALAGENT_API_KEY"] = key
    return e


def test_slugify():
    assert cli.slugify("Yağmurlu İstanbul Sokağı!") == "yagmurlu-istanbul-sokagi"
    assert cli.slugify("../../etc/passwd") == "etc-passwd"
    assert cli.slugify("???") == "image"
    assert len(cli.slugify("a" * 200)) == 48


def test_success_writes_file_and_prints_path(server, tmp_path, capsys):
    out = tmp_path / "images"
    code = cli.main(["Yağmurlu sokak", "--out", str(out), "--preset", "zimage", "--aspect", "16:9"], env(server))
    assert code == 0
    printed = capsys.readouterr().out.strip()
    assert Path(printed) == out / "yagmurlu-sokak-7.png" and Path(printed).read_bytes() == PNG
    path, auth, body = Handler.posts[0]
    assert path == "/api/v2/openai/v1/images/generations" and auth == "Bearer loc_secret"
    assert body["prompt"] == "Yağmurlu sokak" and body["preset"] == "zimage" and body["aspect"] == "16:9"
    assert body["delivery"] == "file" and body["wait"] is True


def test_never_overwrites(server, tmp_path, capsys):
    out = tmp_path / "i"
    cli.main(["kedi", "--out", str(out)], env(server))
    cli.main(["kedi", "--out", str(out)], env(server))
    assert sorted(p.name for p in out.iterdir()) == ["kedi-7-2.png", "kedi-7.png"]


def test_json_output(server, tmp_path, capsys):
    assert cli.main(["kedi", "--out", str(tmp_path), "--json"], env(server)) == 0
    data = json.loads(capsys.readouterr().out)
    assert set(data) == {"path", "id", "seed", "preset"} and data["seed"] == 7 and data["preset"] == "zimage"


def test_missing_key_is_exit_2(server, tmp_path, capsys):
    assert cli.main(["kedi", "--out", str(tmp_path)], env(server, key=None)) == 2
    assert "LOCALAGENT_API_KEY" in capsys.readouterr().err
    assert Handler.posts == []


def test_forbidden_is_exit_2(server, tmp_path, capsys):
    Handler.mode = "forbidden"
    assert cli.main(["kedi", "--out", str(tmp_path)], env(server)) == 2
    assert "Bu model için izniniz yok" in capsys.readouterr().err


def test_comfy_down_and_error_status_are_exit_3(server, tmp_path, capsys):
    Handler.mode = "comfy_down"
    assert cli.main(["kedi", "--out", str(tmp_path)], env(server)) == 3
    assert "ComfyUI" in capsys.readouterr().err
    Handler.mode = "error"
    assert cli.main(["kedi", "--out", str(tmp_path)], env(server)) == 3
    assert "engellendi" in capsys.readouterr().err


def test_running_is_exit_4_and_prints_job_id(server, tmp_path, capsys):
    Handler.mode = "running"
    assert cli.main(["kedi", "--out", str(tmp_path)], env(server)) == 4
    assert "job-123" in capsys.readouterr().err
    assert cli.main(["kedi", "--out", str(tmp_path), "--json"], env(server)) == 4
    assert json.loads(capsys.readouterr().out) == {"id": "job-123", "status": "running"}


def test_unreachable_server_is_exit_3(tmp_path, capsys):
    assert cli.main(["kedi", "--out", str(tmp_path)], env("http://127.0.0.1:9")) == 3
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_localagent_img_cli.py -v`
Expected: FAIL — `FileNotFoundError: ... scripts/localagent-img.py`.

- [ ] **Step 3: Implement**

`scripts/localagent-img.py`:

```python
#!/usr/bin/env python3
"""localagent-img — LocalAgent gorsel uretim API'si icin tek dosyalik istemci (yalniz standart kutuphane).

Kullanim:
  localagent-img "yagmurlu istanbul sokagi" [--preset auto] [--aspect 16:9]
                 [--quality quality] [--out ./images] [--json]

Ortam degiskenleri:
  LOCALAGENT_API_KEY   loc_... kisisel API anahtari (zorunlu)
  LOCALAGENT_API_BASE  sunucu adresi (vars. http://127.0.0.1:9000, orn. https://api.rorcun.com)

Cikis kodlari: 0 basari, 2 yapilandirma/yetki, 3 sunucu/ComfyUI hatasi, 4 zaman asimi (is surer).
Dosya adi: <istem-slug>-<seed>.png ; var olanin ustune yazilmaz (-2, -3 ...).
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

EXIT_OK, EXIT_CONFIG, EXIT_SERVER, EXIT_TIMEOUT = 0, 2, 3, 4
PREFIX = "/api/v2/openai/v1/images"
_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosucgiosu")


def slugify(text, max_len=48):
    s = re.sub(r"[^a-z0-9]+", "-", text.translate(_TR).lower()).strip("-")[:max_len].strip("-")
    return s or "image"


def write_unique(directory, slug, seed, data):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    base = f"{slug}-{seed}"
    n = 1
    while True:
        p = directory / (f"{base}.png" if n == 1 else f"{base}-{n}.png")
        try:
            with open(p, "xb") as f:
                f.write(data)
            return p
        except FileExistsError:
            n += 1


def _http(method, url, key, body=None, timeout=900):
    headers = {"Authorization": f"Bearer {key}"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _detail(raw):
    try:
        return str(json.loads(raw).get("detail") or raw[:200].decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        return raw[:200].decode("utf-8", "replace")


def _err(msg):
    print(msg, file=sys.stderr)


def main(argv=None, env=None):
    env = os.environ if env is None else env
    p = argparse.ArgumentParser(prog="localagent-img", description="LocalAgent ile gorsel uret.")
    p.add_argument("prompt")
    p.add_argument("--preset", default="auto")
    p.add_argument("--aspect", choices=["1:1", "3:4", "4:3", "16:9", "9:16"])
    p.add_argument("--quality", default="quality", choices=["fast", "quality", "max"])
    p.add_argument("--out", default="./images")
    p.add_argument("--json", action="store_true", dest="as_json")
    a = p.parse_args(argv)

    key = (env.get("LOCALAGENT_API_KEY") or "").strip()
    base = (env.get("LOCALAGENT_API_BASE") or "http://127.0.0.1:9000").strip().rstrip("/")
    if not key:
        _err("LOCALAGENT_API_KEY ortam degiskeni gerekli.")
        return EXIT_CONFIG

    body = {"prompt": a.prompt, "preset": a.preset, "quality": a.quality,
            "delivery": "file", "wait": True, "wait_timeout_s": 840}
    if a.aspect:
        body["aspect"] = a.aspect
    try:
        code, raw = _http("POST", f"{base}{PREFIX}/generations", key, body)
    except TimeoutError:
        _err("Zaman asimi: sunucu yanit vermedi.")
        return EXIT_TIMEOUT
    except (urllib.error.URLError, OSError) as e:
        _err(f"Sunucuya ulasilamadi: {e}")
        return EXIT_SERVER
    if code in (401, 403):
        _err(f"Yetki hatasi ({code}): {_detail(raw)}")
        return EXIT_CONFIG
    if code != 200:
        _err(f"Sunucu hatasi ({code}): {_detail(raw)}")
        return EXIT_SERVER

    data = json.loads(raw)
    status = data.get("status")
    if status == "running":
        _err(f"Zaman asimi: is hala suruyor. Is id: {data.get('id')} "
             f"({base}{PREFIX}/jobs/{data.get('id')})")
        if a.as_json:
            print(json.dumps({"id": data.get("id"), "status": "running"}))
        return EXIT_TIMEOUT
    if status != "done":
        _err(f"Gorsel uretilemedi: {data.get('error') or status}")
        return EXIT_SERVER

    try:
        code, img = _http("GET", f"{base}{data['url']}", key, timeout=120)
    except (urllib.error.URLError, OSError) as e:
        _err(f"Dosya indirilemedi: {e}")
        return EXIT_SERVER
    if code != 200:
        _err(f"Dosya indirilemedi ({code}): {_detail(img)}")
        return EXIT_SERVER
    path = write_unique(a.out, slugify(a.prompt), data.get("seed"), img)
    if a.as_json:
        print(json.dumps({"path": str(path), "id": data.get("id"), "seed": data.get("seed"),
                          "preset": data.get("preset")}))
    else:
        print(path)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
```

`docs/agents-image-snippet.md`:

```markdown
# Ajan talimatı: yerel görsel üretimi

Aşağıdaki bloğu projenin `AGENTS.md` / `CLAUDE.md` dosyasına ekleyin (Claude Code, Aider, OpenCode…).

---

## Görsel üretimi

Bir görsel (illüstrasyon, ikon, arka plan, poster) gerektiğinde yerel üretici kullan:

    localagent-img "<görselin tarifi>" --aspect 16:9 --out ./images

- Komut dosya yolunu stdout'a yazar (örn. `./images/yagmurlu-sokak-7.png`); kodda/Markdown'da bu yolu kullan.
- `--preset auto` varsayılandır; yalnızca kullanıcı belirli bir model isterse değiştir.
- Çıkış kodu 0 değilse stderr'deki mesajı kullanıcıya göster; 4 = iş hâlâ sürüyor (id'yi bildir).
- Ortam: `LOCALAGENT_API_KEY` (zorunlu), `LOCALAGENT_API_BASE` (örn. `https://api.rorcun.com`).
- Aynı istem + seed dosyanın üzerine yazmaz (`-2`, `-3` eklenir).

MCP üzerinden bağlıysan aynı iş `generate_image` aracıyla yapılır (`save_dir` yalnızca sunucunun izin verdiği klasörlere yazar).
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_localagent_img_cli.py -v`
Expected: PASS.

---

### Task 10: Depolama raporu servisi ve `GET /api/v2/system/storage`

**Files:**
- Create: `server/services/storage_report.py`
- Modify: `server/config.py` (`COMFY_MODELS_DIR`)
- Modify: `server/routers/system.py`
- Modify: `Dockerfile`, `docker-compose.yml`, `.gitignore`
- Test: `tests/test_storage_report.py` (yeni)

**Interfaces:**
- Consumes: `PRESETS` (`unet`, `text_encoder`, `vae`, `default_loras`), `scripts/comfy_models.json` (`files[].dest`, `files[].presets`), `ComfyClient.health/list_models`, `config.OLLAMA_HOST`, `config.IMAGES_DIR`.
- Produces:
  - `storage_report.expected_files() -> dict[str, list[str]]` (`"folder/name"` → sıralı preset anahtarları; manifestteki `"common"` olduğu gibi gelir)
  - `storage_report.build_report(*, comfy_dir, comfy_names, ollama_tags, ollama_ps, images_dir, ollama_online=True) -> dict`
  - `async storage_report.gather_storage() -> dict`
  - Yanıt: `{"disk": {"comfy_gb","ollama_gb","images_gb","total_gb"}, "comfy_source": "mount"|"api"|"none", "comfy": [{"folder","name","size","used_by","present"}], "missing": [{"name","needed_by"}], "ollama_online", "ollama": [{"name","size","loaded"}], "images": {"count","size"}}`; `GET /api/v2/system/storage` (admin).

- [ ] **Step 1: Write the failing tests**

`tests/test_storage_report.py`:

```python
import httpx
import pytest

from server import config
from server.auth_v2 import current_user
from server.database import User
from server.main import app
from server.services import storage_report as sr

GB = 1024 ** 3


def make_models(root):
    for rel, size in {
        "diffusion_models/z_image_turbo_bf16.safetensors": 10,
        "text_encoders/qwen_3_4b.safetensors": 4,
        "vae/flux_ae.safetensors": 2,
        "loras/orphan.safetensors": 3,                       # hicbir preset kullanmiyor
        "ultralytics/bbox/face_yolov8m.pt": 1,               # manifest 'common'
        "diffusion_models/put_checkpoints_here": 0,
    }.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * size)


def test_expected_files_merges_presets_and_manifest():
    exp = sr.expected_files()
    assert exp["diffusion_models/z_image_turbo_bf16.safetensors"] == ["zimage"]
    assert exp["vae/flux_ae.safetensors"] == ["chroma", "zimage"]
    assert exp["loras/qwen_image_lightning_8step.safetensors"] == ["qwen"]
    assert exp["ultralytics/bbox/face_yolov8m.pt"] == ["common"]
    assert exp["diffusion_models/qwen_image_2.1_bf16.safetensors"] == ["qwen21", "qwen21u"]


def test_build_report_from_mount(tmp_path):
    comfy = tmp_path / "models"
    make_models(comfy)
    images = tmp_path / "images"
    (images / "1").mkdir(parents=True)
    (images / "1" / "a.png").write_bytes(b"x" * 100)
    (images / "1" / "a.webp").write_bytes(b"x" * 20)
    rep = sr.build_report(
        comfy_dir=comfy, comfy_names=None, images_dir=images, ollama_online=True,
        ollama_tags=[{"name": "qwen3:8b", "size": 5 * GB}, {"name": "gpt-oss:20b", "size": 13 * GB}],
        ollama_ps=[{"name": "qwen3:8b"}],
    )
    assert rep["comfy_source"] == "mount"
    by = {f"{r['folder']}/{r['name']}": r for r in rep["comfy"]}
    assert by["diffusion_models/z_image_turbo_bf16.safetensors"]["used_by"] == ["zimage"]
    assert by["loras/orphan.safetensors"]["used_by"] == [] and by["loras/orphan.safetensors"]["size"] == 3
    assert by["ultralytics/bbox/face_yolov8m.pt"]["used_by"] == ["common"]
    assert not any("put_checkpoints_here" in k for k in by)
    miss = {m["name"]: m["needed_by"] for m in rep["missing"]}
    assert miss["text_encoders/t5xxl_fp8_e4m3fn_scaled.safetensors"] == ["chroma"]
    assert "diffusion_models/z_image_turbo_bf16.safetensors" not in miss
    assert rep["ollama"] == [{"name": "qwen3:8b", "size": 5 * GB, "loaded": True},
                             {"name": "gpt-oss:20b", "size": 13 * GB, "loaded": False}]
    assert rep["images"] == {"count": 1, "size": 120}
    assert rep["disk"]["ollama_gb"] == 18.0 and rep["disk"]["comfy_gb"] == 0.0
    assert rep["disk"]["total_gb"] == 18.0


def test_build_report_falls_back_to_comfy_api_names(tmp_path):
    rep = sr.build_report(
        comfy_dir=None, images_dir=tmp_path / "none", ollama_tags=[], ollama_ps=[], ollama_online=False,
        comfy_names={"diffusion_models": ["z_image_turbo_bf16.safetensors"], "vae": ["flux_ae.safetensors"],
                     "text_encoders": [], "loras": []},
    )
    assert rep["comfy_source"] == "api" and rep["ollama_online"] is False
    assert all(r["size"] is None and r["present"] for r in rep["comfy"])
    assert {m["name"] for m in rep["missing"]} >= {"text_encoders/qwen_3_4b.safetensors"}
    assert rep["images"] == {"count": 0, "size": 0}


def test_build_report_without_any_source_reports_none(tmp_path):
    rep = sr.build_report(comfy_dir=None, comfy_names=None, images_dir=tmp_path, ollama_tags=[], ollama_ps=[])
    assert rep["comfy_source"] == "none" and rep["comfy"] == [] and rep["missing"] == []


@pytest.fixture
def client_as():
    def _as(user):
        app.dependency_overrides[current_user] = lambda: user
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    yield _as
    app.dependency_overrides.clear()


async def test_endpoint_is_admin_only_and_uses_mount(client_as, monkeypatch, tmp_path):
    make_models(tmp_path / "m")
    monkeypatch.setattr(config, "COMFY_MODELS_DIR", str(tmp_path / "m"))

    async def fake_ollama():
        return True, [{"name": "a:1", "size": GB}], []

    monkeypatch.setattr(sr, "_fetch_ollama", fake_ollama)
    admin = User(id=1, username="a", pass_hash="x", role="admin")
    user = User(id=2, username="u", pass_hash="x", role="user")
    async with client_as(user) as c:
        assert (await c.get("/api/v2/system/storage")).status_code == 403
    async with client_as(admin) as c:
        r = await c.get("/api/v2/system/storage")
    body = r.json()
    assert r.status_code == 200 and body["comfy_source"] == "mount"
    assert body["ollama"] == [{"name": "a:1", "size": GB, "loaded": False}]
    assert any(x["name"] == "orphan.safetensors" and x["used_by"] == [] for x in body["comfy"])


async def test_endpoint_unmounted_empty_dir_uses_comfy_names(client_as, monkeypatch, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setattr(config, "COMFY_MODELS_DIR", str(empty))

    async def fake_ollama():
        return False, [], []

    async def fake_names():
        return {"diffusion_models": ["z_image_turbo_bf16.safetensors"], "vae": [], "text_encoders": [], "loras": []}

    monkeypatch.setattr(sr, "_fetch_ollama", fake_ollama)
    monkeypatch.setattr(sr, "_fetch_comfy_names", fake_names)
    admin = User(id=1, username="a", pass_hash="x", role="admin")
    async with client_as(admin) as c:
        body = (await c.get("/api/v2/system/storage")).json()
    assert body["comfy_source"] == "api" and body["comfy"][0]["size"] is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_storage_report.py -v`
Expected: FAIL — `ImportError: cannot import name 'storage_report'`.

- [ ] **Step 3: Implement**

`server/config.py` — `IMAGE_API_MAX_ACTIVE` satırının altına:
```python
# Admin 'Modeller & Depolama' sayfasi: ComfyUI models klasorunun (salt-okunur) konteyner icindeki yolu.
# Bos/baglanmamissa sayfa yalniz ComfyUI'nin /models ad listesine duser (boyut yok).
COMFY_MODELS_DIR = os.getenv("COMFY_MODELS_DIR", "").strip()
```

`server/services/storage_report.py`:

```python
"""Admin 'Modeller & Depolama' sayfasi icin salt-okunur disk/model raporu (silme/indirme YOK)."""
import asyncio
import json
import logging
from pathlib import Path

import httpx

from .. import config
from .comfy_client import ComfyClient, ComfyError
from .image_presets import PRESETS

log = logging.getLogger(__name__)

_GB = 1024 ** 3
_MANIFEST = config.BASE_DIR / "scripts" / "comfy_models.json"
_API_FOLDERS = ("diffusion_models", "text_encoders", "vae", "loras")


def _gb(n: int) -> float:
    return round(n / _GB, 2)


def expected_files() -> dict[str, list[str]]:
    """'klasor/ad' -> o dosyayi kullanan preset anahtarlari (PRESETS alanlari + indirme manifesti)."""
    exp: dict[str, set[str]] = {}
    for p in PRESETS.values():
        exp.setdefault(f"diffusion_models/{p.unet}", set()).add(p.key)
        exp.setdefault(f"text_encoders/{p.text_encoder}", set()).add(p.key)
        exp.setdefault(f"vae/{p.vae}", set()).add(p.key)
        for lora in p.default_loras:
            exp.setdefault(f"loras/{lora.name}", set()).add(p.key)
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
        if len(parts) < 2 or any(x.startswith(".") for x in parts):
            continue
        if parts[-1].startswith("put_") and parts[-1].endswith("_here"):
            continue
        out.append({"folder": parts[0], "name": "/".join(parts[1:]), "size": p.stat().st_size})
    return out


def _scan_images(root: Path) -> tuple[int, int]:
    count = size = 0
    if root.is_dir():
        for p in root.rglob("*"):
            if p.is_file():
                size += p.stat().st_size
                count += p.suffix == ".png" and not p.name.endswith(".preview.png")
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
    missing = ([{"name": k, "needed_by": v} for k, v in sorted(exp.items()) if k not in seen]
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


async def _fetch_ollama() -> tuple[bool, list[dict], list[dict]]:
    try:
        async with httpx.AsyncClient(timeout=5.0) as c:
            tags = (await c.get(f"{config.OLLAMA_HOST}/api/tags")).json().get("models", [])
            try:
                ps = (await c.get(f"{config.OLLAMA_HOST}/api/ps")).json().get("models", [])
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
    for folder in _API_FOLDERS:
        try:
            out[folder] = await comfy.list_models(folder)
        except ComfyError:
            out[folder] = []
    return out


async def gather_storage() -> dict:
    mount = Path(config.COMFY_MODELS_DIR) if config.COMFY_MODELS_DIR else None
    mounted = bool(mount) and mount.is_dir() and any(mount.iterdir())
    online, tags, ps = await _fetch_ollama()
    names = None if mounted else await _fetch_comfy_names()
    return await asyncio.to_thread(
        build_report, comfy_dir=mount if mounted else None, comfy_names=names,
        ollama_tags=tags, ollama_ps=ps, images_dir=config.IMAGES_DIR, ollama_online=online)
```

`server/routers/system.py`:
```python
from ..auth_v2 import current_user, require_admin
from ..services import storage_report
```
ve dosya sonuna:
```python
@router.get("/storage")
async def storage(admin: User = Depends(require_admin)):
    """Admin: indirilmis modeller (ComfyUI dosyalari, Ollama, uretilen gorseller) ve boyutlari. Salt-okunur."""
    return await storage_report.gather_storage()
```

`Dockerfile` — `COPY server/ ./server/` satırının altına:
```dockerfile
# Depolama raporu (server/services/storage_report.py) preset<->dosya eslesmesi icin manifesti okur.
COPY scripts/comfy_models.json ./scripts/comfy_models.json
```

`docker-compose.yml`:
- `environment:` altına (`IMAGE_PROMPT_MODEL` satırının altına):
```yaml
      - COMFY_MODELS_DIR=/comfy-models
```
- `volumes:` altına:
```yaml
      # Admin 'Modeller & Depolama' sayfasi icin ComfyUI models klasoru (salt-okunur).
      # .env icinde COMFY_MODELS_HOST_DIR=C:/AI/ComfyUI_windows_portable/ComfyUI/models verin;
      # verilmezse bos bir klasore baglanir ve sayfa yalniz ComfyUI ad listesini gosterir.
      - ${COMFY_MODELS_HOST_DIR:-./data/.comfy-models-unmounted}:/comfy-models:ro
```

`.gitignore` sonuna: `/data/.comfy-models-unmounted/`

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_storage_report.py -v`
Expected: PASS.

---

### Task 11: "Modeller & Depolama" sayfası (React)

**Files:**
- Create: `web/src/api/storage.ts`
- Create: `web/src/pages/panel/StoragePage.tsx`
- Modify: `web/src/layouts/PanelLayout.tsx` (nav + başlık)
- Modify: `web/src/App.tsx` (lazy import + route)

**Interfaces:**
- Consumes: `GET /api/v2/system/storage` (Task 10), `getPresets()` (`web/src/api/images.ts`; `missing`, `available_qualities`, `sensitive`).
- Produces: route `/models` (admin), nav öğesi `storage`.

- [ ] **Step 1: Implement**

`web/src/api/storage.ts`:

```ts
import { api } from './client'

export interface StorageComfyFile { folder: string; name: string; size: number | null; used_by: string[]; present: boolean }
export interface StorageReport {
  disk: { comfy_gb: number; ollama_gb: number; images_gb: number; total_gb: number }
  comfy_source: 'mount' | 'api' | 'none'
  comfy: StorageComfyFile[]
  missing: { name: string; needed_by: string[] }[]
  ollama_online: boolean
  ollama: { name: string; size: number; loaded: boolean }[]
  images: { count: number; size: number }
}

export const getStorage = () => api.get<StorageReport>('/api/v2/system/storage').then((r) => r.data)

export const fmtBytes = (b: number | null | undefined) => {
  if (b == null) return '—'
  if (b >= 1024 ** 3) return `${(b / 1024 ** 3).toFixed(2)} GB`
  if (b >= 1024 ** 2) return `${(b / 1024 ** 2).toFixed(1)} MB`
  if (b >= 1024) return `${(b / 1024).toFixed(0)} KB`
  return `${b} B`
}
```

`web/src/pages/panel/StoragePage.tsx`:

```tsx
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { fmtBytes, getStorage, type StorageReport } from '../../api/storage'
import { getPresets } from '../../api/images'

type Tab = 'comfy' | 'ollama' | 'presets' | 'images'
const TABS: { id: Tab; label: string }[] = [
  { id: 'comfy', label: 'ComfyUI dosyaları' },
  { id: 'ollama', label: 'Ollama' },
  { id: 'presets', label: 'Presetler' },
  { id: 'images', label: 'Görseller' },
]
const card = { background: 'var(--surface)', border: '1px solid var(--border)' } as const

function DiskBar({ disk }: { disk: StorageReport['disk'] }) {
  const total = Math.max(disk.total_gb, 0.0001)
  const parts = [
    { label: 'ComfyUI', gb: disk.comfy_gb, color: 'var(--accent)' },
    { label: 'Ollama', gb: disk.ollama_gb, color: 'var(--success)' },
    { label: 'Görseller', gb: disk.images_gb, color: 'var(--text-3)' },
  ]
  return (
    <div className="rounded-2xl p-4 mb-5" style={card}>
      <div className="flex items-baseline justify-between mb-2">
        <span className="text-sm font-semibold" style={{ color: 'var(--text)' }}>Toplam {disk.total_gb.toFixed(2)} GB</span>
        <span className="text-xs" style={{ color: 'var(--text-3)' }}>
          {parts.map((p) => `${p.label} ${p.gb.toFixed(2)} GB`).join(' · ')}
        </span>
      </div>
      <div className="flex h-3 rounded-full overflow-hidden" style={{ background: 'var(--surface-2)' }}>
        {parts.map((p) => <div key={p.label} title={`${p.label}: ${p.gb.toFixed(2)} GB`}
          style={{ width: `${(p.gb / total) * 100}%`, background: p.color }} />)}
      </div>
    </div>
  )
}

function Badge({ children, tone }: { children: React.ReactNode; tone: 'ok' | 'warn' | 'muted' }) {
  const color = tone === 'ok' ? 'var(--success)' : tone === 'warn' ? 'var(--error)' : 'var(--text-3)'
  return <span className="text-[10px] px-1.5 py-0.5 rounded-full whitespace-nowrap"
    style={{ background: `color-mix(in srgb, ${color} 15%, transparent)`, color }}>{children}</span>
}

function Table({ heads, children }: { heads: string[]; children: React.ReactNode }) {
  return (
    <div className="rounded-2xl overflow-x-auto" style={{ border: '1px solid var(--border)' }}>
      <table className="w-full text-sm" style={{ minWidth: 560 }}>
        <thead><tr style={{ background: 'var(--surface-2)' }}>
          {heads.map((h) => <th key={h} className="text-left px-4 py-2.5 font-semibold" style={{ color: 'var(--text-2)' }}>{h}</th>)}
        </tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}

const td = 'px-4 py-2.5'

export default function StoragePage() {
  const [tab, setTab] = useState<Tab>('comfy')
  const q = useQuery({ queryKey: ['storage'], queryFn: getStorage, refetchInterval: 60000 })
  const presetsQ = useQuery({ queryKey: ['image-presets'], queryFn: getPresets, enabled: tab === 'presets', retry: false })

  if (q.isLoading) return <div className="p-6 text-sm" style={{ color: 'var(--text-3)' }}>Yükleniyor…</div>
  if (q.isError || !q.data) return <div className="p-6 text-sm" style={{ color: 'var(--error)' }}>Depolama bilgisi alınamadı.</div>
  const d = q.data

  return (
    <div>
      <DiskBar disk={d.disk} />
      <div className="flex gap-1 mb-4 flex-wrap">
        {TABS.map((t) => (
          <button key={t.id} onClick={() => setTab(t.id)} className="text-sm px-3 py-1.5 rounded-lg"
            style={{ background: tab === t.id ? 'var(--accent)' : 'var(--surface-2)', color: tab === t.id ? '#fff' : 'var(--text-2)' }}>
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'comfy' && (
        <>
          {d.comfy_source !== 'mount' && (
            <p className="text-xs mb-3" style={{ color: 'var(--text-3)' }}>
              {d.comfy_source === 'api'
                ? 'ComfyUI model klasörü bağlı değil — yalnızca ComfyUI’nin ad listesi gösteriliyor (boyut yok). .env içinde COMFY_MODELS_HOST_DIR verin.'
                : 'ComfyUI model klasörü bağlı değil ve ComfyUI çevrimdışı.'}
            </p>
          )}
          <Table heads={['Klasör', 'Dosya', 'Boyut', 'Kullanan presetler']}>
            {d.comfy.map((f) => (
              <tr key={`${f.folder}/${f.name}`} style={{ borderTop: '1px solid var(--border)', background: 'var(--surface)' }}>
                <td className={td} style={{ color: 'var(--text-3)' }}>{f.folder}</td>
                <td className={`${td} break-all`} style={{ color: 'var(--text)' }}>{f.name}</td>
                <td className={td} style={{ color: 'var(--text-2)' }}>{fmtBytes(f.size)}</td>
                <td className={td}>
                  {f.used_by.length === 0 ? <Badge tone="muted">kullanılmıyor</Badge>
                    : <div className="flex gap-1 flex-wrap">{f.used_by.map((k) => <Badge key={k} tone="ok">{k}</Badge>)}</div>}
                </td>
              </tr>
            ))}
          </Table>
          {d.missing.length > 0 && (
            <div className="rounded-2xl p-4 mt-4" style={card}>
              <div className="text-sm font-semibold mb-2" style={{ color: 'var(--text)' }}>Eksik dosyalar</div>
              {d.missing.map((m) => (
                <div key={m.name} className="text-xs flex gap-2 flex-wrap items-center py-0.5" style={{ color: 'var(--text-2)' }}>
                  <span className="break-all">{m.name}</span>
                  {m.needed_by.map((k) => <Badge key={k} tone="warn">{k}</Badge>)}
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {tab === 'ollama' && (
        <>
          {!d.ollama_online && <p className="text-xs mb-3" style={{ color: 'var(--error)' }}>Ollama’ya ulaşılamadı.</p>}
          <Table heads={['Model', 'Boyut', 'Durum']}>
            {d.ollama.map((m) => (
              <tr key={m.name} style={{ borderTop: '1px solid var(--border)', background: 'var(--surface)' }}>
                <td className={td} style={{ color: 'var(--text)' }}>{m.name}</td>
                <td className={td} style={{ color: 'var(--text-2)' }}>{fmtBytes(m.size)}</td>
                <td className={td}>{m.loaded ? <Badge tone="ok">bellekte</Badge> : <Badge tone="muted">diskte</Badge>}</td>
              </tr>
            ))}
          </Table>
        </>
      )}

      {tab === 'presets' && (
        <div className="grid gap-3" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))' }}>
          {presetsQ.isLoading && <div className="text-sm" style={{ color: 'var(--text-3)' }}>Yükleniyor…</div>}
          {presetsQ.data?.presets.map((p) => {
            const ready = p.available_qualities.length > 0
            return (
              <div key={p.key} className="rounded-2xl p-4" style={card}>
                <div className="flex items-center gap-2 flex-wrap mb-1">
                  <span className="text-sm font-semibold" style={{ color: 'var(--text)' }}>{p.label}</span>
                  {p.sensitive && <Badge tone="warn">hassas</Badge>}
                  <Badge tone={ready ? 'ok' : 'warn'}>{ready ? 'hazır' : 'eksik'}</Badge>
                </div>
                <div className="text-xs mb-2" style={{ color: 'var(--text-3)' }}>{p.description}</div>
                {!ready && p.missing.map((m) => <div key={m} className="text-xs break-all" style={{ color: 'var(--error)' }}>{m}</div>)}
                {ready && <div className="text-xs" style={{ color: 'var(--text-2)' }}>Kaliteler: {p.available_qualities.join(', ')}</div>}
              </div>
            )
          })}
        </div>
      )}

      {tab === 'images' && (
        <div className="rounded-2xl p-4 text-sm" style={{ ...card, color: 'var(--text-2)' }}>
          {d.images.count} görsel · {fmtBytes(d.images.size)} (önizleme ve küçük resimler dahil)
        </div>
      )}
    </div>
  )
}
```

`web/src/layouts/PanelLayout.tsx`:
1. lucide import listesine `HardDrive` ekle.
2. `NAV_ITEMS` içinde `models` öğesinin altına:
```tsx
  { id: 'storage', label: 'Modeller & Depolama', icon: HardDrive, path: '/models', match: (p) => p === '/models', adminOnly: true },
```
3. `TITLES` içine: `storage: ['Modeller & Depolama', 'İndirilmiş modeller, disk kullanımı ve preset durumu'],`

`web/src/App.tsx`:
- Lazy import: `const StoragePage = lazyPage(() => import('./pages/panel/StoragePage'))`
- Route (admin sayfası kendi rol kontrolünü yapar; burada sayfa admin menüsünden erişilir ve uç `require_admin` ile korunur): `<Route path="/models" element={<StoragePage />} />` — `/studio` rotasının altına.

- [ ] **Step 2: Build to verify**

Run: `cd web && npm run build`
Expected: `tsc` ve `vite build` hatasız biter.

---

### Task 12: Belgeler, son doğrulama ve devreye alma

**Files:**
- Modify: `README.md` (yeni bölüm: `## Aider / uzak vibe coding` başlığından hemen önce)
- Modify: `mcp/README.md` (araç tablosu + ortam değişkenleri)
- Modify: `web/src/pages/panel/ApiKeysPage.tsx` (kapsam placeholder'ı)
- Modify: `docs/superpowers/specs/2026-10-03-image-api-and-storage-design.md` (durum satırı)

- [ ] **Step 1: README bölümü**

`README.md` içinde `## Aider / uzak vibe coding` satırının hemen ÜSTÜNE (dosya UTF-8; Edit aracıyla ekle) şu bölümü ekle:

```markdown
## Görsel API'si (CLI ajanlar / OpenCode / MCP)

Yerel görsel üretimi API anahtarıyla dışarıdan kullanılabilir. Anahtar kapsamı (`API Bağlantıları` → Kapsam, virgülle):

| Kapsam | Anlamı |
|---|---|
| boş | tam erişim (görsel uçları dahil), teslim `both` |
| `images` | görsel uçlarına izin, teslim `both` |
| `images:file` / `images:inline` / `images:both` | izin + varsayılan teslim profili |
| başka (örn. `read`) | görsel uçlarını **açmaz** (403) |

Uçlar (`Authorization: Bearer loc_...`), önek `/api/v2/openai/v1/images`:

- `POST /generations` — gövde: `prompt`, `preset` (`auto`), `quality`, `aspect`, `seed`, `skip_craft`, `negative`, `delivery`, `wait`, `wait_timeout_s`. `wait=true` (gövde ya da `?wait=true`) biterse `{id,status:"done",seed,preset,width,height,title,url,preview_url[,preview_b64]}`; süre dolarsa `{id,status:"running"}`.
- `GET /jobs/{id}`, `POST /jobs/{id}/cancel`, `GET /{id}/file?variant=full|preview|thumb`.
- Anahtar başına eşzamanlı aktif iş sınırı: `IMAGE_API_MAX_ACTIVE` (vars. 3) → `429` + `Retry-After`.

**CLI (uzak ajanlar):** `python scripts/localagent-img.py "istem" --aspect 16:9 --out ./images` (`LOCALAGENT_API_KEY`, `LOCALAGENT_API_BASE`). Ajan talimatı: `docs/agents-image-snippet.md`.

**MCP:** `generate_image` aracı (`yerel-ollama` sunucusu). Ortam: `LOCALAGENT_API_KEY`, `LOCALAGENT_API_BASE` (vars. `http://127.0.0.1:9000`), `IMAGE_SAVE_ROOTS` (yazmaya izin verilen klasörler; boş = dosya yazma kapalı).

**Model izinleri:** Admin → Kullanıcılar → "Modeller". Varsayılan: genel modeller açık, hassas modeller (`chroma`, `qwen21u`) admin onayı ister. Stüdyo, sohbet aracı, MCP ve API aynı kuralı uygular.

**Modeller & Depolama (admin):** `.env` içine `COMFY_MODELS_HOST_DIR=C:/AI/ComfyUI_windows_portable/ComfyUI/models` ekleyin (salt-okunur bağlanır); verilmezse sayfa yalnızca ComfyUI ad listesini gösterir.
```

- [ ] **Step 2: `mcp/README.md` ve ApiKeysPage**

`mcp/README.md` araç tablosuna satır ekle:
```
| `generate_image` | yerel ComfyUI (API üzerinden) | Görsel üretir; `LOCALAGENT_API_KEY` gerekir. Yol/URL metin olarak, `inline`/`both` ise önizleme görseli de döner; `save_dir` yalnızca `IMAGE_SAVE_ROOTS` içine yazar |
```
`web/src/pages/panel/ApiKeysPage.tsx` (satır ~100) placeholder'ı:
```tsx
              placeholder="Kapsam: boş=tam, images, images:file, images:inline (virgülle)"
```

- [ ] **Step 3: Spec durum satırını güncelle**

`docs/superpowers/specs/2026-10-03-image-api-and-storage-design.md` 3. satırdaki `uygulama planı bekliyor, kod yazılmadı` → `uygulandı (plan: docs/superpowers/plans/2026-10-03-image-api-and-storage.md)`.

- [ ] **Step 4: Tam test paketi + frontend derlemesi**

Run: `.venv/Scripts/python.exe -m pytest -q`
Expected: tümü geçer (başlangıç 152 + bu planın yeni testleri), 0 failed.

Run: `cd web && npm run build`
Expected: hatasız.

- [ ] **Step 5: Devreye alma ve canlı doğrulama (kullanıcı onayıyla)**

1. `.env` içinde `COMFY_MODELS_HOST_DIR` yoksa, ComfyUI'nin gerçek `models` yolunu doğrula (`Test-Path`) ve satırı ekle (gizli değer değildir; `.env`'in geri kalanına dokunma).
2. `docker compose up -d --build` — ardından `docker compose logs --tail 50` ile hata olmadığını doğrula; `alembic` yerine `init_db` ALTER yedeği kolonu ekler.
3. API anahtarı oluştur (Panel → API Bağlantıları, kapsam `images:file`) ve:
   `LOCALAGENT_API_KEY=... python scripts/localagent-img.py "küçük bir deneme görseli" --preset zimage --quality fast --out ./images` → dosya yolu basılmalı (ComfyUI açık olmalı; GPU kullanır — başlamadan kullanıcıya sor).
4. Admin → Kullanıcılar → "Modeller" penceresini ve `/models` sayfasını Browser pane'de aç; disk çubuğu, sekmeler ve "eksik/kullanılmıyor" etiketlerini gözle.
5. OpenCode MCP görsel içeriğini gösteriyor mu? (Spec açık nokta 1) — kurulumdan sonra birlikte denenecek; metin yolu her durumda vardır.
