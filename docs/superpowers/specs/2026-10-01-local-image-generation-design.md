# Yerel Görsel Üretim (ComfyUI) — Tasarım

Tarih: 2026-10-01 · Durum: onaylandı (brainstorming)

## Amaç

LocalAgent'a tamamen yerel, içerik filtresi olmayan bir görsel üretim hattı eklemek.
Kullanıcının isteğini abliterated (ret davranışı kaldırılmış) bir LLM, hedef görsel
modelin üslubunda detaylı bir prompt'a çevirir; ComfyUI görseli üretir. Hem sohbet
içinden (tool call) hem ayrı bir Stüdyo sayfasından kullanılır.

## Sabit kararlar

| Konu | Karar |
|---|---|
| Görsel motoru | ComfyUI, Windows host'ta (Ollama gibi), `127.0.0.1:8188`. Container `host.docker.internal:8188` ile erişir. Asla Caddy'ye açılmaz. |
| Presetler | `chroma` (Chroma1-HD, sansürsüz), `zimage` (Z-Image-Turbo, hızlı foto), `qwen` (Qwen-Image-2512 Q8_0 GGUF + Lightning LoRA, CPU offload) |
| Prompt LLM | `huihui_ai/Qwen3.6-abliterated:35b` (ayar: `IMAGE_PROMPT_MODEL`) |
| Arayüz | Sohbette `generate_image` tool'u + ayrı Stüdyo sayfası (`/studio`) |
| Erişim | Kullanıcı bayrakları `can_generate_images`, `can_nsfw_images`. Admin her ikisine de sahip sayılır. |
| LoRA | Stüdyo'da preset başına 0–3 LoRA (ComfyUI `loras` klasöründen listelenir) + preset varsayılan LoRA'ları |
| Dış API | Bu sürümde YOK |
| Tek sabit sınır | Reşit olmayanları içeren cinsel içerik reddedilir + audit log. Başka içerik filtresi yok. |

## Mimari

```
Web (Sohbet tool kartı / Stüdyo)
   │ POST /api/v2/images/jobs        (veya sohbette generate_image tool'u)
   ▼
routers/images.py ── yetki (can_generate_images / can_nsfw_images)
   ▼
services/image_jobs.py      tek worker'lı asyncio kuyruğu, DB'de iş kaydı
   ▼
services/image_pipeline.py  işin adımları:
   1. image_guard         hard-block kontrolü (anahtar kelime)
   2. prompt_crafter      abliterated LLM → JSON {preset, prompt, negative, aspect, title, blocked}
   3. model_gate.image()  büyük Ollama modellerini boşalt, ortak kilidi al
   4. workflow_builder    preset + kalite + LoRA → ComfyUI API-format workflow (Python ile kurulur)
   5. comfy_client        /prompt → /history poll (+ /ws ilerleme) → /view ile PNG
   6. comfy_client.free   kuyruk boşsa /free (unload_models, free_memory)
   7. image_store         data/images/<user_id>/<job_id>.png + .webp küçük resim, DB güncelle
```

### Bileşenler

- `server/services/comfy_client.py` — HTTP istemcisi: `health()`, `object_info()`, `list_models(folder)`, `submit(workflow) -> prompt_id`, `wait(prompt_id, on_progress)`, `fetch_image(...)`, `interrupt()`, `free()`.
- `server/services/image_presets.py` — 3 presetin dataclass tanımı (dosya adları, adım/CFG/sampler, çözünürlük tablosu, prompt üslup notu, varsayılan LoRA'lar).
- `server/services/workflow_builder.py` — saf fonksiyon: `build(preset, quality, prompt, negative, width, height, seed, loras) -> dict`. Aşamalar: base, LoRA zinciri, refine (piksel 1.5× + düşük denoise), face detail (Impact Pack), upscale (4×, sonra 0.5×).
- `server/services/prompt_crafter.py` — Ollama `/api/chat`, `format: "json"`, presete özel sistem promptu, otomatik preset seçimi, `blocked` alanı.
- `server/services/image_guard.py` — saf fonksiyon `is_blocked(text) -> bool` (TR+EN: cinsel terim ∧ reşit olmayan terimi).
- `server/services/image_jobs.py` — kuyruk, worker, ilerleme sözlüğü (in-memory), iptal, açılışta yarım işleri `error` yapma.
- `server/services/image_pipeline.py` — tek işi uçtan uca çalıştırır, OOM'da bir kez tekrar + bir kalite seviyesi düşürme.
- `server/services/model_gate.py` — yeni `image()` context manager: aynı `_lock`, tüm büyük Ollama modellerini boşaltır.
- `server/tools/image_tool.py` — `generate_image(request, preset?, aspect?)` tool'u; işi kuyruğa alır, hemen döner (`images: [{job_id}]`).
- `server/routers/images.py` — `/api/v2/images/...` uç noktaları.
- DB: `GeneratedImage` tablosu + `User.can_generate_images`, `User.can_nsfw_images`.
- Web: `api/images.ts`, `pages/StudioPage.tsx`, `components/images/ImageJobCard.tsx`, MessageList entegrasyonu, Admin UsersTab bayrakları, PanelLayout menü öğesi.

## Presetler

| | chroma | zimage | qwen |
|---|---|---|---|
| Difüzyon | Chroma1-HD (UNETLoader, `weight_dtype=fp8_e4m3fn`) | Z-Image-Turbo bf16 | Qwen-Image-2512 Q8_0 (UnetLoaderGGUF) |
| Metin kodlayıcı | T5-XXL fp8 | Qwen3-4B | Qwen2.5-VL-7B fp8 |
| VAE | Flux `ae.safetensors` | Flux `ae.safetensors` | `qwen_image_vae` |
| Adım / CFG / sampler | 26 / 4.0 / euler, beta | 8 / 1.0 / res_multistep, simple | 8 / 1.0 / euler, simple + Lightning 8-step LoRA |
| Negatif | evet | hayır | hayır |
| Model sampling | — | ModelSamplingAuraFlow shift 3 | ModelSamplingAuraFlow shift 3 |
| Çözünürlükler | 1:1 1024², 3:4 896×1152, 4:3 1152×896, 16:9 1344×768, 9:16 768×1344 | aynı | 1:1 1328², 3:4 1140×1472, 4:3 1472×1140, 16:9 1664×928, 9:16 928×1664 |

Sayılar başlangıç değeridir; duman testi ölçümleriyle kalibre edilir. CLIPLoader `type`
değerleri ve Impact Pack giriş adları kurulu ComfyUI'ın `/object_info` çıktısından doğrulanır.

### Ölçülen süreler (2026-10-02)

NVIDIA GeForce RTX 4070 Ti SUPER (16 GB) üzerinde, Ollama boşken, ComfyUI sıcak başlangıç değil (her kombinasyon `free()` sonrası çalıştırıldı; soğuk model yükleme her satıra dahil), 1:1 çözünürlük, `scripts/image_smoke.py`. Tepe VRAM, `nvidia-smi` GPU toplam kullanımıdır (taban ~1.8 GB masaüstü dahil).

| preset | kalite | süre (sn) | tepe VRAM (MiB) |
|---|---|---|---|
| chroma | fast | 55.4 | 15359 |
| chroma | quality | 139.5 | 15616 |
| chroma | max | 148.8 | 15635 |
| zimage | fast | 14.8 | 15423 |
| zimage | quality | 36.2 | 15457 |
| zimage | max | 43.1 | 15297 |
| qwen | fast | 83.8 | 15415 |
| qwen | quality | 134.4 | 15412 |
| qwen | max | 145.6 | 15429 |

HATA/OOM yok; 9 görselin hepsi gözle kontrol edildi (qwen posterinde "ISTANBUL" ve "LOCAL AGENT" doğru yazılıyor). Not: `max` çıktısı chroma/zimage için 3072x3072, qwen için 3984x3984 (1:1); qwen `quality` 1992x1992.

## Kalite seviyeleri

- `fast` — yalnız base.
- `quality` (varsayılan) — base → VAEDecode → 1.5× büyüt → VAEEncode → KSampler denoise 0.32 → FaceDetailer (face_yolov8m, denoise 0.35).
- `max` — `quality` + 4x-UltraSharp → 0.5× ölçek (net 2×).

## Prompt üretici

Girdi: ham istek (her dil), seçili preset (`auto` olabilir), `allow_nsfw`.
Çıktı (JSON): `{"preset","prompt","negative","aspect","title","blocked"}`.
Otomatik preset: görselde yazı/poster/tabela/karmaşık çok nesneli sahne → `qwen`; açık
yetişkin içerik ve `allow_nsfw` → `chroma`; diğer → `zimage`. Prompt İngilizce yazılır;
görselde yazılacak metin tırnak içinde orijinal dilinde kalır. `allow_nsfw=false` ise
sistem promptu SFW tutmayı söyler ve negatif'e `nsfw, nudity` eklenir. Geçersiz JSON →
bir kez tekrar → yine olmazsa ham istek prompt olarak kullanılır.

## Hata yönetimi

| Durum | Davranış |
|---|---|
| ComfyUI kapalı | `health()` false → iş `error: "Görsel motoru çalışmıyor"`; Stüdyo banner; tool modele hata metni döner |
| Eksik model/node | `/api/v2/images/presets` her preset için `available` + `missing[]` döner |
| OOM (`execution_error` içinde "out of memory"/"OutOfMemory") | `free()` → bir kez tekrar → olmazsa bir alt kalite → olmazsa error |
| Zaman aşımı / iptal | `interrupt()`; durum `cancelled`/`error`. Üst sınır: chroma 300 sn, zimage 120 sn, qwen 420 sn |
| Uygulama yeniden başladı | açılışta `queued`/`running` işler `error: "Sunucu yeniden başladı"` |

## VRAM

Sıra: prompt üretici (LLM GPU'da) → `model_gate.image()` kilidi alır, büyük Ollama
modellerini boşaltır → ComfyUI → kuyrukta başka iş yoksa `free()` → kilit bırakılır.
Görsel işi sürerken dahili büyük model istekleri kilidi bekler (API istisnası değişmez).

## Veri modeli — `generated_images`

`id` (uuid hex), `user_id`, `chat_id` (null), `status` (queued|running|done|error|cancelled),
`preset` (null = auto), `quality`, `aspect`, `user_prompt`, `final_prompt`, `negative_prompt`,
`title`, `seed`, `width`, `height`, `loras_json`, `workflow_json`, `file_path`, `thumb_path`,
`error`, `nsfw` (bool, istekteki izin), `skip_craft` (bool, prompt olduğu gibi), `elapsed_ms`,
`created_at`, `finished_at`.

Stüdyo'daki "Tekrar üret" / "Varyasyon", `skip_craft=true` + son prompt + son negatif ile
yeni iş açar (aynı / yeni seed). Yetki kontrolü `server/services/image_perms.py`'de;
dosya işlemleri `server/services/image_store.py`'de.

## Test

- pytest birim: guard, workflow_builder (node bağlantıları, seed, LoRA zinciri, kalite aşamaları), crafter JSON doğrulama/yönlendirme, comfy_client (httpx MockTransport), image_jobs akışı (sahte pipeline), router yetkileri.
- `scripts/image_smoke.py`: gerçek ComfyUI üzerinde 3 preset × 3 kalite, süre + VRAM ölçümü.
- Tarayıcı: Stüdyo üretimi, sohbette tool kartı, admin bayrakları.

## Kapsam dışı

Dış OpenAI uyumlu görsel API'si, img2img/inpaint/düzenleme, video, çoklu kullanıcı adil kuyruk, LoRA indirme arayüzü.
