# Görsel Üretim API'si, Dış İstemci Teslimi ve "Modeller & Depolama" Sayfası — Tasarım

Tarih: 2026-10-03 · Durum: **tasarım onaylandı** (hibrit yaklaşım + admin onaylı model izinleri); uygulandı (plan: docs/superpowers/plans/2026-10-03-image-api-and-storage.md)
Önceki spec: `2026-10-01-local-image-generation-design.md` (orada "Dış API: YOK" yazıyordu; bu belge onu kapsama alır).


## Amaç

1. CLI ajanları (Claude Code, Aider vb.) ve OpenCode gibi uygulamalar, yerel görsel üretimini API anahtarıyla kullanabilsin.
2. Sonuç iki biçimde teslim edilsin: **dosya** (istemcinin `./images/` klasörüne) ve **satır içi** (arayüzde doğrudan gösterim), isteğe bağlı olarak ikisi birden.
3. Admin, sistemde indirilmiş/kurulu her modeli (ComfyUI dosyaları, Ollama modelleri, üretilen görseller) boyutlarıyla tek sayfada görsün.
4. **Hangi görsel modellerin kullanılabileceği, yetişkin içerik izni gibi, kullanıcı başına admin panelinden yönetilsin** (Stüdyo, sohbet aracı ve yeni API aynı kuralı uygular).

## Sabit kararlar

| Konu | Karar |
|---|---|
| Yaklaşım | **Hibrit**: sunucu çekirdeği + MCP aracı + `localagent-img` komutu |
| İstemci konumu | Uzak (api.rorcun.com) **ve** yerel; tasarım ikisinde de çalışır |
| Dosya yazma | **Sunucu istemcinin klasörüne yazmaz.** Uzak/yerel fark etmeksizin dosyayı yazan istemci tarafıdır (CLI komutu). MCP aracı yalnızca ana makinede, izin verilen kök klasörlere yazabilir |
| Kimlik | Mevcut `loc_...` API anahtarları; teslim profili `ApiKey.scopes` alanında tutulur (**API anahtarı tarafında şema değişikliği yok**; model izinleri için `users` tablosuna tek kolon eklenir, bkz. bölüm 6) |
| Model izinleri | Kullanıcı başına admin onaylı; varsayılan: **genel modeller açık, hassas modeller (`chroma`, `qwen21u`) admin onayı ister** |
| İçerik sınırı | Değişmez: yalnızca `image_guard` + crafter `blocked`. API yolu da aynı hattı kullanır; ek filtre yok |
| ComfyUI | Yalnızca `127.0.0.1:8188`; bu belgedeki hiçbir şey onu dışarı açmaz |

## 1) Sunucu çekirdeği

Yeni router `server/routers/images_api.py`, önek `/api/v2/openai/v1/images` (OpenAI proxy ile aynı önek ailesi). Kimlik: `Authorization: Bearer loc_...`; geçersiz/iptal edilmiş anahtar → 401. Yetki, anahtarın sahibi olan kullanıcının `can_generate_images` / `can_nsfw_images` bayraklarından okunur (mevcut `image_perms`).

### Scope sözleşmesi (`ApiKey.scopes`, virgülle ayrılmış)

- Boş = tam erişim (mevcut davranış); görsel uçları dahil.
- `images` = görsel uçlarına izin; teslim profili belirtilmediyse `both`.
- `images:file`, `images:inline`, `images:both` = izin + varsayılan teslim profili.
- Başka scope'lar (örn. yalnız sohbet için) görsel uçlarını **açmaz**; 403.

### Uçlar

| Uç | Davranış |
|---|---|
| `POST /generations` | Gövde: `prompt` (zorunlu), `preset` (`auto` varsayılan), `quality`, `aspect`, `seed`, `skip_craft`, `negative`, `delivery` (`file`/`inline`/`both`, anahtar profilini geçersiz kılar), `wait` (bool), `wait_timeout_s` (varsayılan 600, en çok 900). `n` yalnızca 1. `wait=false`: `{"id","status":"queued"}`. `wait=true`: bitince `{"id","status":"done","seed","preset","width","height","title","url","preview_url"}` (+ `delivery` `inline`/`both` ise `preview_b64`). Süre dolarsa `{"id","status":"running"}` (hata değil) |
| `GET /jobs/{id}` | Mevcut `job_dict` + `stage`/`progress`; yalnızca anahtarın sahibi (admin hepsini) |
| `GET /{id}/file?variant=full\|preview\|thumb` | PNG / WebP; `preview` en uzun kenar 1024 px, WebP kalite ~80, hedef ~300 KB; ilk istekte üretilip `<job>.preview.webp` olarak önbelleğe alınır |
| `POST /jobs/{id}/cancel` | Sahip iptal eder |

Aynı iş hattı kullanılır (`image_jobs.enqueue` → pipeline); API yalnızca yeni bir giriş kapısıdır, `chat_id` boş kalır.

### Kötüye kullanım sınırı

Anahtar başına eşzamanlı **aktif** (queued+running) iş sınırı: `IMAGE_API_MAX_ACTIVE` (varsayılan 3) → aşılırsa `429` + `Retry-After`. Her API işi audit loguna `image_api_job` olarak (kullanıcı adı, anahtar adı, preset) yazılır; anahtarın kendisi hiçbir zaman loglanmaz. (Bu, ilk özellik incelemesinde "kuyruk sınırı yok" diye parklanan eksiği API yolu için kapatır; Stüdyo/sohbet yolu ayrı kalır.)

## 2) İstemci adaptörleri

### 2a) MCP aracı `generate_image`

`mcp/ollama_mcp.py` içindeki mevcut FastMCP sunucusuna (`yerel-ollama`) eklenir. İmza: `generate_image(prompt, preset="auto", aspect=None, quality="quality", delivery=None, save_dir=None)`.

- Röle, uygulamaya `LOCALAGENT_API_BASE` (varsayılan `http://127.0.0.1:9000`) ve `LOCALAGENT_API_KEY` ile bağlanır; işler o anahtarın sahibi adına çalışır. Anahtar yoksa araç kayıtlı ama "yapılandırılmamış" metni döndürür.
- Akış: `POST /generations?wait=true` → sonuç. Dönen içerik: **her zaman** metin (yol/URL, seed, preset, boyut); `inline`/`both` ise ek olarak `Image` içeriği (önizleme).
- `save_dir` yalnızca `IMAGE_SAVE_ROOTS` (işletim sistemi yol ayırıcısıyla ayrılmış liste, **varsayılan boş = yazma kapalı**) içindeki bir klasörse yazılır; yol çözümlenip `is_relative_to` ile doğrulanır, aksi hâlde araç hata metni döner. Dosya adı: `<istem-slug>-<seed>.png`, var olanın üzerine yazılmaz (`-2`, `-3`…).
- `file` profili: önizleme eklenmez; yalnızca yol/URL.

### 2b) `scripts/localagent-img.py`

Tek dosya, yalnızca standart kütüphane (`urllib`/`json`), uzak CLI ajanlar için. `localagent-img "istem" [--preset auto] [--aspect 16:9] [--quality quality] [--out ./images] [--json]`. `LOCALAGENT_API_BASE` ve `LOCALAGENT_API_KEY` ortam değişkenlerinden okur. Akış: `POST /generations?wait=true` → `full` dosyayı indir → `--out` (varsayılan `./images`) içine `<slug>-<seed>.png` yaz (üzerine yazma yok) → yolu stdout'a bas (`--json`: `{"path","id","seed","preset"}`). Çıkış kodları: 0 başarı, 2 yapılandırma, 3 sunucu/ComfyUI hatası, 4 zaman aşımı. Dosya adı yalnızca `[a-z0-9-]` içerir (istemden türetilen güvenli slug, en çok 48 karakter). Ajan talimatı için `docs/` altında kısa bir `AGENTS.md` parçası eklenir.

## 3) Teslim mantığı (tek tabloda)

| Profil | Önizleme (satır içi) | Dosya yolu/URL | Dosyaya yazma |
|---|---|---|---|
| `file` | yok | var | CLI komutu `./images`'e yazar; MCP yalnızca izinli `save_dir` verilirse |
| `inline` | var | var | isteğe bağlı (`save_dir`/`--out`) |
| `both` | var | var | istemci isterse |

Etkin profil: istekteki `delivery` → anahtarın scope'u → `both`. Satır içi görselin **istemcide gerçekten gösterilip gösterilmediği** istemciye bağlıdır (OpenCode bir terminal uygulaması; MCP görsel içeriğini render etmeyebilir). Bu yüzden her yanıtta yol/URL metin olarak da bulunur; görsel gösterilemese bile akış bozulmaz.

## 4) Hata yönetimi

| Durum | Davranış |
|---|---|
| ComfyUI kapalı | 503, gövdede `"Görsel motoru (ComfyUI) çalışmıyor"`; MCP/CLI aynı metni döndürür |
| İzin yok / scope yok | 403 (kullanıcı bayrağı yok), 403 (scope yok), 401 (anahtar geçersiz) |
| Aktif iş sınırı | 429 + `Retry-After` |
| Güvenlik sınırı (`blocked`) | iş `error`, mesaj mevcut metinle; `image_blocked` audit kaydı mevcut mantıkla |
| Bekleme süresi doldu | 200 + `status:"running"`; istemci `GET /jobs/{id}` ile sorar (CLI: çıkış 4 ve iş id'sini basar) |
| `save_dir` izinsiz | araç hata metni; hiçbir şey yazılmaz |

## 5) "Modeller & Depolama" sayfası (yalnızca admin)

Route `/models`, `PanelLayout` menüsünde `adminOnly`. Uç: `GET /api/v2/system/storage` (admin).

**Veri kaynakları:**
- *ComfyUI dosyaları:* `COMFY_MODELS_DIR` (konteynerde salt-okunur bağlama, örn. `- C:/AI/ComfyUI_windows_portable/ComfyUI/models:/comfy-models:ro` ve `COMFY_MODELS_DIR=/comfy-models`). Ayarlı değilse sayfa "klasör bağlı değil" gösterir ve yalnızca ComfyUI'nin `/models/{klasör}` ad listesine düşer (boyut olmaz).
- *Ollama modelleri:* Ollama `/api/tags` (ad, boyut) + `/api/ps` (şu an yüklü mü).
- *Üretilen görseller:* `DATA_DIR/images` toplam boyutu ve adet.
- *Preset ilişkisi:* `PRESETS` alanları (`unet`, `text_encoder`, `vae`, `default_loras`) + `scripts/comfy_models.json` ("common" dosyalar) → her dosya için `used_by` listesi; hiçbir preset'in kullanmadığı dosya "kullanılmıyor" etiketi alır.

**Yanıt şekli (özet):** `{ "disk": {"comfy_gb","ollama_gb","images_gb","total_gb"}, "comfy": [{"folder","name","size","used_by":[…],"present":true}], "missing": [{"name","needed_by":[…]}], "ollama": [{"name","size","loaded":false}], "images": {"count","size"} }`.

**Arayüz:** üstte disk özeti (yığılmış çubuk: ComfyUI / Ollama / görseller), ardından sekmeler *ComfyUI dosyaları* · *Ollama* · *Presetler* (her preset için gereken dosyalar ve hazır/eksik göstergesi; `GET /api/v2/images/presets` içindeki `missing` verisi kullanılır) · *Görseller*. **Yalnızca gösterim; silme/indirme düğmesi yok.**

## 6) Model izinleri (admin onaylı)

**Kural:** Bir kullanıcının kullanabileceği preset kümesi `image_perms.allowed_presets(user)` ile hesaplanır; tek doğruluk kaynağıdır. Admin her zaman tüm preset'leri kullanır (mevcut "admin her şeye sahip" kuralı).

**Depolama:** `users.allowed_image_presets` (TEXT, NULL, virgüllü preset anahtarları). Anlamı: `NULL` = varsayılan küme; boş string = hiçbir model; `"zimage,chroma"` = tam bu liste. Bilinmeyen anahtarlar yok sayılır. Migration `e1f2a3b4c5d6_add_user_allowed_image_presets` (down_revision `d1e2f3a4b5c6`) + `init_db` içindeki additive `ALTER TABLE` yedeği (mevcut kalıp).

**Varsayılan küme:** `image_presets` içinde `SENSITIVE_PRESETS = ("chroma", "qwen21u")`; varsayılan = diğer tüm preset'ler (`zimage`, `qwen21`, `qwen`). Yetişkin içerik bayrağı (`can_nsfw_images`) ayrı kalır ve crafter'ın NSFW talimatını belirler; model izni "hangi model" sorusunu, bayrak "hangi içerik" sorusunu yönetir. Bu değişiklik, hassas modelleri şimdiye dek kullanan mevcut izinli kullanıcılardan admin onaylayana kadar o iki modeli geri alır.

**Uygulama noktaları (hepsi aynı fonksiyonu çağırır):**
| Yer | Davranış |
|---|---|
| `POST /api/v2/images/jobs` (Stüdyo) ve `POST …/openai/v1/images/generations` (API) | Açık preset izinli değilse **403** `"Bu model için izniniz yok"`. `auto` her zaman kabul edilir (aşağıdaki sınırlama uygulanır) |
| `GET /api/v2/images/presets` | Yalnızca izinli preset'leri döndürür; Stüdyo listesinde yalnızca onlar görünür. İzinli hiç preset yoksa Stüdyo "Hiçbir model için izniniz yok, yöneticinizden isteyin" der |
| Sohbet aracı `generate_image` ve MCP aracı | Açık preset izinsizse açıklayıcı metin döner (iş açılmaz); aracın `preset` enum'u kullanıcıya göre daraltılmaz (şema sabit), kontrol çalışma anındadır |
| Prompt yazarı (`auto`) | `system_prompt()` yalnızca izinli preset'leri ve yönlendirmeleri anlatır; `parse()` izinsiz bir seçimi sunucu tarafında izinli olana düşürür (öncelik: `zimage` izinliyse o, değilse listedeki ilk) |
| Pipeline / worker | İzin, iş çalışırken kullanıcıdan **yeniden okunur** (`image_jobs._process`): iş kuyruktayken izin geri alınırsa iş `error: "Bu model için izniniz kaldırıldı"` ile biter. Pipeline'a `allowed_presets` verilir ve `crafter` çıktısı bununla sınırlanır |

**Admin arayüzü ve API:**
- `PATCH /api/v2/admin/users/{id}/image-perms` gövdesine `allowed_image_presets: list[str] | null` eklenir (`null` = varsayılana dön; listedeki her anahtar `PRESETS` içinde olmalı, yoksa 422). Audit: `admin_set_image_presets` (kullanıcı, eski → yeni).
- `GET /api/v2/admin/users` her kullanıcı için `allowed_image_presets` (ham) ve `effective_image_presets` (hesaplanmış) döndürür.
- Yeni küçük uç `GET /api/v2/admin/image-presets` → `[{"key","label","sensitive"}]` (ComfyUI'den bağımsız, statik katalog).
- Admin → Kullanıcılar satırında, mevcut görsel/yetişkin düğmelerinin yanında **"Modeller"** düğmesi; açılan pencerede preset başına onay kutusu (hassas olanlar işaretli etiketle), "Varsayılana dön" ve "Kaydet". Etkin küme satırda kısa rozetlerle görünür.
- "Modeller & Depolama" sayfasındaki preset kartları `sensitive` etiketini gösterir.

## 7) Test stratejisi

- API: anahtar doğrulama (geçersiz/iptal), scope matrisi (boş, `images`, `images:file`, yalnız sohbet scope'u), aktif iş sınırı (429), `wait` zaman aşımı yolu, başkasının işi 404, `preview` üretimi ve önbelleği (boyut ≤ 1024 px), dosya yolu güvenliği. ComfyUI/pipeline sahte (mevcut test düzeni).
- MCP aracı: sahte HTTP istemcisiyle; `save_dir` izin listesi (içinde/dışında/`..`/mutlak yol), `file` vs `inline` içerik, yapılandırılmamış durum.
- CLI: sahte sunucuyla dosya yazımı, güvenli slug, üzerine yazmama, çıkış kodları.
- Depolama uç noktası: geçici klasörle (boyut, `used_by`, eksik dosya), bağlama yokken geri düşüş.
- Model izinleri: `allowed_presets` matrisi (admin, NULL, boş, liste, bilinmeyen anahtar), Stüdyo/API 403, `presets` filtreleme, crafter kısıtı (izinsiz seçimin düşürülmesi), iş kuyruktayken izin geri alma (`error`), PATCH doğrulama (422/audit), migration (tek head) ve `init_db` ALTER yedeği.
- Frontend: tip derlemesi + elle Stüdyo benzeri doğrulama (özellikle "Modeller" penceresi).

## Kapsam dışı

img2img/düzenleme, sunucudan istemci diskine doğrudan yazma, model silme/indirme arayüzü, anahtar başına özel kota/faturalama, OpenAI `size` parametresi (yerine `aspect`).

## Açık noktalar (uygulamadan önce netleşmeli)

0. **Karara bağlandı:** model izinlerinin varsayılanı = genel açık, hassas (`chroma`, `qwen21u`) onaylı.

1. OpenCode MCP görsel içeriğini gösteriyor mu? (Kurulumdan sonra birlikte denenecek; metin yolu her durumda var.)
2. Röleye hangi kullanıcının anahtarı verilecek? (Varsayım: sahibin kendi `loc_` anahtarı; tek kullanıcılı kullanım.)
3. `IMAGE_API_MAX_ACTIVE` varsayılanı 3 yeterli mi?
4. `COMFY_MODELS_DIR` bağlaması `docker-compose.yml`'a eklenecek; Windows yolu kullanıcının makinesine özgü olduğundan `.env` ile verilmesi mi tercih edilir?
