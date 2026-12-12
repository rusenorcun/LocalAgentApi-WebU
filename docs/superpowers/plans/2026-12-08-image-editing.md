# Yerel Görsel Düzenleme (Image Edit) — Plan

Tarih: 2026-12-08 · Durum: taslak, onay bekliyor

## 1. Fizibilite — sonuç: EVET, yeni model indirmeden

Kurulu ComfyUI'a (RTX 4070 Ti SUPER, 16 GB) `/object_info` ile bakıldı:

| Bulgu | Anlamı |
|---|---|
| `TextEncodeQwenImage21` → `images` (COMFY_AUTOGROW, 0–16 adet) + opsiyonel `vae` | **Zaten kurulu Qwen-Image 2.1 modeli referans görselle düzenlemeyi doğal olarak destekliyor.** Bugün `_build_qwen21` bu girişi boş bırakıyor. |
| `qwen_image_2.1_bf16`, `qwen3vl_8b_int8_convrot`, `qwen_image_2.1_vae_bf16` kurulu | Ek indirme gerekmez. |
| `TextEncodeQwenImageEdit(Plus)`, `ReferenceLatent`, `FluxKontextImageScale` mevcut | Yedek yol: Qwen-Image-Edit-2511 / FLUX.1 Kontext dev ileride eklenebilir. |
| `LoadImage`, `ImageScaleToTotalPixels`, `InpaintModelConditioning`, `SetLatentNoiseMask`, `VAEEncodeForInpaint` mevcut | Kaynak görsel yükleme ve maskeli (inpaint) düzenleme için gereken çekirdek node'lar hazır. |

Z-Image Turbo için klasik img2img (VAEEncode + denoise<1) de mümkün ama "talimatla düzenleme"
yapamaz; yalnızca "varyasyon / stil kaydırma" modu olarak sunulabilir.

**Risk (Faz 0'da kapandı):** 2.1'in düzenleme kalitesi ölçüldü ve yeterli bulundu; Qwen-Image-Edit-2511
yedeğine gerek yok. Ayrıntı: §1.1.

### 1.1 Faz 0 sonuçları (2026-12-08)

Betik: `scripts/image_edit_spike.py` · çıktılar: `data/image_smoke/edit/` · kaynaklar Z-Image ile üretildi
(portre 896×1152, kafe vitrini 1152×896). Qwen-Image 2.1, 25 adım, referans `resolution=1024`.

Süreler (her çalıştırmadan sonra `/free` ile, sn):

| Senaryo | Hızlı ~1 MP | Kaliteli ~2.25 MP | Maksimum ~4 MP |
|---|---|---|---|
| Ceket rengi (portre) | 38 | 61 | 250* |
| Gözlük ekle (portre) | 169* | 73 | 218* |
| Arka plan değiştir (portre) | 60 | 277* | 124 |
| Bisiklet sil (kafe) | 40 | 74 | 124 |
| Tabela yazısı (kafe) | 35 | 66 | 124 |
| Suluboya stili (kafe) | 34 | 65 | 125 |

\* İlk turda çalıştırmalar arasında `/free` yoktu: süreler dalgalandı ve `background/max`'ta ComfyUI
bağlantısı koptu. Her denemeden sonra `/free` eklenince süreler tutarlı oldu: **Hızlı ~35–40 sn,
Kaliteli ~65–75 sn, Maksimum ~125 sn**; tepe VRAM 14.4–16.0 GB (kartın sınırında).

Kalite (gözle + ölçümle):
- 6 senaryonun 6'sı başarılı: kimlik/yüz, poz, arka plan korunuyor; yalnız istenen değişiyor.
  Bisiklet temiz siliniyor, tabela yazısı aynı yazı tipi/renkle değişiyor.
- **Kadraj kayması yok.** Gözle "yakınlaşma" sanılan durum, büyük görsellerin ekranda büyük
  gösterilmesinden kaynaklı bir yanılgıydı. Ölçüm (kaynağın kırpılmış/ölçeklenmiş halleriyle en iyi
  eşleşme; 1.10'luk yapay yakınlaşmayla doğrulandı): tüm çıktılarda zoom = 1.00. Değişmeyen bölgelerde
  kaynağa uzaklık yüksek çözünürlükte daha DÜŞÜK (Hızlı 0.15 → Kaliteli 0.08).
- Denenen alternatifler, gerek yok:
  - `resolution` = çıktı boyutu: fark çok küçük (0.08 → 0.05), süre %25–40 daha uzun.
  - 1 MP'de düzenleyip 4x-UltraSharp ile büyütmek: daha hızlı (~38 sn), ama doğal yüksek çözünürlüklü
    düzenlemeden daha az sadık (0.15).

Kararlar:
1. Preset: `qwen21`, referans `resolution=1024`, çıktı boyutu kaynağın en-boy oranıyla, kaliteye göre
   1 / 2.25 / 4 MP (32'nin katı). Üç kalite kademesi de açık kalabilir.
2. **Her düzenleme işinden sonra koşulsuz `comfy.free()`.** Bugünkü `should_free=lambda: _q().empty()`
   ardışık işlerde belleği boşaltmıyor ve bu durum çökmeye yol açtı. En azından Maksimum düzenlemede
   zorunlu tutulmalı.
3. AUTOGROW giriş adı API formatında `images.image_1` (doğrulandı).
4. Ek bulgu: `discard_output`, ComfyUI dosyayı hâlâ açık tutarken çağrılınca `WinError 32` alıyor;
   kısa bir yeniden deneme gerekli. Üretimde de görülebilecek, var olan bir sorun.

## 2. Kapsam

- **Faz 1 (MVP):** Talimatla düzenleme — 1 kaynak görsel (+ en fazla 2 ek referans) + metin talimatı
  → yeni görsel. Kaynak: galerideki kendi görselim veya yükleme.
- **Faz 2:** Maskeli düzenleme (fırçayla alan seç, yalnız orası değişsin) + Z-Image varyasyon modu.
- **Faz 3:** Dış API (`/v1/images/edits`, OpenAI uyumlu), MCP `edit_image` aracı, sohbette
  "bunu mavi yap" ile son görsele zincirleme düzenleme.

Kapsam dışı: video, katman/PSD, outpaint (Faz 2 sonrası değerlendirilir).

## 3. Mimari değişiklikler

### 3.1 Veri modeli (`server/database.py` + Alembic migrasyonu)
`GeneratedImage`'a:
- `mode` : `"generate" | "edit" | "variation"` (varsayılan `generate`)
- `source_json` : kaynak listesi `[{"kind":"image","id":...} | {"kind":"upload","id":...}]`
- `mask_path` : Faz 2 için, nullable
- `parent_id` : düzenlenen görselin id'si (galeride "düzenleme zinciri" için)

Yeni tablo `ImageUpload` (id, user_id, path, w, h, sha256, created_at) — yüklenen kaynaklar
`data/images/uploads/<user>/` altında; 24 saat kullanılmayanlar temizlenir (`storage_report`a dahil).

### 3.2 ComfyUI istemcisi (`comfy_client.py`)
- `upload_image(png: bytes, name) -> str` : `POST /upload/image` (subfolder `localagent`, `overwrite=true`).
- `discard_input(name)` : `discard_output` ile aynı güvenlik kuralıyla `COMFY_INPUT_DIR/localagent`
  altındaki kopyayı iş bitince siler (yeni config: `COMFY_INPUT_DIR`).

### 3.3 Workflow kurucu (`workflow_builder.py`)
- `build_edit(preset, quality, prompt, negative, sources: list[str], seed, mask=None) -> dict`
  - `LoadImage(image=<comfy input adı>)` × N → `ImageScaleToTotalPixels(megapixels=~1.0)`
  - `TextEncodeQwenImage21(clip, prompt, negative_prompt, resolution=1024, vae=vae, images.image_1=…)`
  - Çıkış boyutu: kaynak en-boy oranı korunur, kaliteye göre MP (`fast 1 / quality 1.5 / max 2`),
    32'nin katı → yeni `edit_target_size(src_w, src_h, quality)` (`image_presets.py`).
  - `EmptyLatentImage` → `KSampler(denoise=1.0)` → `VAEDecode` → `SaveImage`.
  - Faz 2 maske: `LoadImageMask` + `InpaintModelConditioning(noise_mask=True)`; sonuçta
    `ImageCompositeMasked` ile maske dışı pikseller orijinalden geri yazılır (kayıpsız koruma).
- `build_variation(...)` (Faz 2, Z-Image): `VAEEncode` + `KSampler(denoise=strength)`.
- Faz 0'da AUTOGROW girişinin API-formatındaki adı (`images.image_1` mi `image_1` mi) `/object_info`
  + gerçek gönderimle doğrulanır; `validate()` bu girişleri tanıyacak şekilde testle sabitlenir.

### 3.4 Prompt üretici (`prompt_crafter.py`)
Yeni `craft_edit(instruction, ...)`: talimatı **sahne tarifine çevirmez**; kısa, emir kipinde,
İngilizce bir düzenleme talimatı üretir ("Change the jacket to red leather, keep face, pose,
background unchanged"). Korunacakları açıkça yazan bir "keep …" eki ekler. `skip_craft` desteklenir.

### 3.5 Pipeline + kuyruk (`image_pipeline.py`, `image_jobs.py`)
- `JobSpec`'e `mode`, `sources`, `mask` eklenir; `run()` moda göre `build` / `build_edit` seçer.
- Kaynaklar `model_gate.image()` içinde ComfyUI'a yüklenir, `finally`'de `discard_input` ile silinir.
- OOM planı aynı kalır (aynı kalite ×2 → bir alt kalite); düzenlemede referans çözünürlüğü de düşürülür.
- `enqueue()` sahiplik kontrolü: kaynak görsel/yükleme isteyen kullanıcıya ait olmalı.

### 3.6 Güvenlik
- `image_guard` talimata da uygulanır.
- **Yüklenen (dışarıdan gelen) görsellerde `allow_nsfw` her zaman kapalı** — gerçek kişilerin
  fotoğraflarından müstehcen/aldatıcı içerik üretimini engellemek için. Sadece kullanıcının
  bu uygulamada ürettiği görsellerin düzenlemesinde mevcut NSFW izni geçerli olur.
- Yükleme limitleri: PNG/JPEG/WebP, ≤ 20 MB, ≤ 25 MP; Pillow ile yeniden kodlanır (EXIF/metadata atılır).
- Audit: `image_edit` olayı (kaynak türü + id).

### 3.7 HTTP API
Panel (`routers/images.py`):
- `POST /api/v2/images/uploads` (multipart) → `{upload_id, width, height}`
- `POST /api/v2/images/jobs` gövdesine `mode`, `source_image_ids`, `source_upload_ids`, `mask_upload_id`
- `GET /presets` yanıtına preset başına `supports_edit: bool` (şimdilik yalnız `qwen21`)

Dış API (`routers/images_api.py`, Faz 3):
- `POST /v1/images/edits` — OpenAI uyumlu multipart (`image[]`, `prompt`, `mask?`), mevcut
  anahtar kapsamı/kota/teslim (`key_delivery`) mantığını yeniden kullanır.

### 3.8 Arayüz (`web/src/pages/StudioPage.tsx`, `api/images.ts`)
- Üretim/Düzenleme sekmesi. Düzenlemede: kaynak alanı (galeriden seç / sürükle-bırak / yapıştır),
  ek referans küçük resimleri (max 2), talimat kutusu, kalite seçici (en-boy kaynaktan gelir).
- Galeri kartında **"Düzenle"** butonu → görseli kaynak olarak Studio'ya taşır.
- Sonuçta önce/sonra karşılaştırma kaydırıcısı; `parent_id` zinciri ile "düzenleme geçmişi".
- Faz 2: canvas üstünde fırça/silgi maske editörü (maske PNG olarak yüklenir).
- Sohbet (`MessageList.tsx`): üretilmiş görsel mesajında "Düzenle" aksiyonu.

### 3.9 Ajan / MCP (Faz 3)
- `server/tools/image_tool.py`: `edit_image(image_id, instruction)` aracı; sohbetteki son görselin
  id'si bağlama verilir → "bunu gece sahnesine çevir" çalışır.
- `mcp/ollama_mcp.py` + `scripts/localagent-img.py`: `edit` alt komutu / aracı.

## 4. Uygulama sırası

| # | İş | Çıktı / doğrulama |
|---|---|---|
| 0 | ✅ **Spike** (`scripts/image_edit_spike.py`): 6 senaryo × 3 kalite, qwen21 | Tamamlandı: kalite yeterli, yedek model gerekmiyor (§1.1) |
| 1 | ✅ DB alanları + `ImageUpload` + Alembic `a3b4c5d6e7f8` | `tests/test_migrations.py` (upgrade/downgrade) |
| 2 | ✅ `comfy_client.upload_image/discard_input` (+ WinError 32 yeniden deneme) | `tests/test_comfy_client.py`, `test_comfy_output_discard.py` |
| 3 | ✅ `build_edit` + `edit_target_size` + `validate` (LoadImage adı çalışma anında) | `tests/test_workflow_builder.py`; gerçek `/object_info`: sorun yok |
| 4 | ✅ `craft_edit` (kısa İngilizce talimat + "Keep … unchanged") | `tests/test_prompt_crafter.py`, `test_image_pipeline.py` |
| 5 | ✅ Pipeline/kuyruk edit modu, sahiplik, yüklemede NSFW kapalı, her düzenlemeden sonra `/free` | `tests/test_image_jobs.py` |
| 6 | ✅ Panel API: `POST /uploads`, `GET /uploads/{id}/file`, `POST /jobs` (`mode`, `sources`), `presets.edit_available` | `tests/test_images_router.py` |
| 7 | ✅ Studio Üret/Düzenle sekmesi, kaynak seçici (yükle/sürükle/yapıştır + 2 referans), galeri "Düzenle", önce/sonra kaydırıcısı | Tarayıcıda uçtan uca doğrulandı (2026-12-08, ayrı test DB'si): yükle → LLM talimatı → 67 sn; galeriden zincirleme düzenleme → 37 sn |
| 8 | Faz 2: maske editörü + inpaint + Z-Image varyasyon | — |
| 9 | Faz 3: `/v1/images/edits`, MCP/CLI, sohbet aracı (✅ sohbet aracı `edit_image`, 2026-12-09) | `tests/test_images_api.py`, `test_mcp_tools.py`, `test_image_tool.py` |

Tahmini efor: Faz 0 yarım gün · Faz 1 (adım 1–7) 2–3 gün · Faz 2 1–2 gün · Faz 3 1 gün.

### Faz 1 notları
- Uygulanan varsayılanlar (açık sorular 2–3): ayrı izin yok, `qwen21` preset izni yeterli;
  yüklemeler `IMAGE_UPLOAD_TTL_HOURS` (24) sonra, yeni bir yükleme sırasında temizlenir
  (bekleyen/çalışan işlerin kaynakları hariç).
- **Docker:** ✅ Çözüldü. `docker-compose.yml`, `.env`'deki `COMFY_HOST_DIR` altındaki
  `output/localagent` ve `input/localagent` klasörlerini `/comfy-output` ve `/comfy-input` altına bağlar
  (`COMFY_OUTPUT_DIR` / `COMFY_INPUT_DIR`). ComfyUI'nin geri kalanına yazma izni yok. Birikmiş 23 eski
  çıktı kopyası silindi.
- Admin dahil kimse başkasının görselini kaynak olarak kullanamaz.

## 5. Açık sorular
1. ~~Faz 0 sonucu yetersizse Qwen-Image-Edit-2511 indirilsin mi?~~ Gerek yok (§1.1).
2. Düzenleme yetkisi ayrı bir izin mi olsun, yoksa `qwen21` preset izni yeterli mi?
3. Yüklenen görseller ne kadar saklansın (öneri: 24 saat, sonuç görseli kalıcı)?
