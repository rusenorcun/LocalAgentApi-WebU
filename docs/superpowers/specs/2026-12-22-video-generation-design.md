# LTX-2.5 video üretimi — tasarım

Durum: onaylandı (2026-12-22). Dış API (`images_api`) ve MCP desteği ilk sürümün dışındadır.

## Yaklaşım
Video, mevcut görsel kuyruğunun yeni bir modudur (`mode='video'`): tek worker, `model_gate.video()` (görsel kapısı + tüm Ollama modellerini boşaltma),
iptal, galeri ve sahiplik kuralları aynen kullanılır.

## Çekirdek (`video_presets.py`, `workflow_builder.build_video`)
- Preset `ltx25`, `PRESETS` dışında `VIDEO_PRESETS` içindedir; "auto" görsel seçimi onu seçemez.
- Kalite: `fast` (~0,4 MP), `quality` (~0,9 MP). Süre: 3 / 5 / 10 sn, 24 fps. Çıktı sesli H.264 MP4.
- Kaynak görsel verilirse ilk kare olur; en-boy kaynaktan gelir.
- Kapak karesi aynı ComfyUI grafiğinden PNG olarak çıkar (sunucuda ffmpeg yok).

## API sözleşmesi (`/api/v2/images`)
- `POST /jobs`: `mode:"video"`, `request`, `quality: fast|quality`, `aspect|null`, `duration_s: 3|5|10`
  (varsayılan 5), `seed`, `skip_craft`, `chat_id`, `sources` (0 veya 1 adet `{kind,id}`).
  `quality:"max"` ya da birden çok kaynak → 422. İzin yok → 403. Kaynak kullanıcıya ait, bitmiş bir
  GÖRSEL değilse (video dahil) → 404. `mode:"edit"` kaynağı da video olamaz (404).
- `GET /presets` → `modes` listesinde `video` kipi: `available`, `missing`, `qualities`, `durations`,
  `max_sources` (görselden video kurulu değilse 0). Tanım: `server/services/image_modes.py`.
  `presets` listesi yalnız görsel presetlerini içerir. İzin yoksa `video` kipi listelenmez.
- İş nesnesi: `mode:"video"`, `preset:"ltx25"`, `duration_s: number|null` (görselde null).
- `GET /{id}/file`: videoda `video/mp4` (Range destekli), `?thumb=1` her zaman webp kapak.

## Veri
- `generated_images.duration_s INTEGER NULL` (alembic + SQLite additive ALTER).
- `DATA_DIR/images/<user>/<job>.mp4` + `<job>.webp`. Silme ikisini de kaldırır.

## İzin ve içerik
- `can_use_video(user)`: admin → evet; `can_generate` şart; `allowed_image_presets` NULL → evet;
  liste ise `ltx25` içermeli. Admin izin listesi `ltx25`'i de gösterir ve kabul eder.
- `allowed_presets()` yalnız görsel presetlerini döndürmeye devam eder.
- `image_guard` ve istem yazarının `blocked` alanı aynen uygulanır; yüklenen kaynakta NSFW kapalıdır.
  Sohbete eklenen fotoğraf da yükleme sayılır.

## Hata davranışı
- OOM: aynı kalitede bir kez daha, sonra bir alt kalite. İş bitince her zaman `/free`.
- Zaman aşımı: preset `timeout_s`. İptal: `/interrupt`. Çıktı kopyaları ComfyUI'dan silinir.

## Sohbet
- `generate_video(request, aspect?, duration_s?, from_image?, image_id?)`; sonuç kartı `images` alanıyla
  taşınır (job_id). `edit_image`'ın "son görsel" araması videoları atlar.
