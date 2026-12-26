# Yerel Ollama Sohbet Sunucusu

Ollama üzerinde çalışan modelinizi (varsayılan `qwen3.6:35b-a3b-q4_K_M`), kayıtlı kullanıcılara özel sohbet geçmişiyle, web arayüzü üzerinden sunan yerel sunucu. Veritabanı yok — her şey `.json` dosyalarında saklanır.

## Özellikler

- Kullanıcı adı + şifre ile kayıt/giriş (bcrypt hash, JWT oturum)
- Her kullanıcıya otomatik özel klasör: `data/users/<kullanıcı>/`
- Her sohbet ayrı `.json` dosyası, sohbet başına 250k token saklama sınırı
- Tek GPU için sıra (queue) — istekler tek tek işlenir, bellek taşmaz
- Kayan pencere: tam geçmiş diskte, modele `num_ctx` kadar son mesaj gider
- Token token streaming yanıt (SSE)
- Dosya yükleme: PDF/Office/görsel/metin — metin markitdown ile, görseller modele doğrudan görüntü olarak (multimodal)
- Güvenlik: rate limit, brute-force koruması, güvenlik başlıkları, HTTPS (Caddy)

## Dosya yükleme ve analiz

Mesaj kutusundaki 📎 ile dosya eklenir. Sunucu dosyayı işleyip bir sonraki mesaja iliştirir.

**Metin** markitdown ile çıkarılır (PDF, docx, pptx, xlsx, html, csv, txt...).

**Görseller** için iki mod var:

### Görsel → metin (caption) — VARSAYILAN, 16GB için önerilen

`IMAGE_TO_TEXT=true` iken: PDF'teki görseller akıllıca çıkarılır (metinli sayfada gömülü görsel, taranmış sayfada tüm sayfa; küçük logo/ikonlar elenir, tekrarlar atlanır), her görsel **ayrı küçük bir VL modeliyle** (`qwen3-vl:8b`) tek tek metne dökülür ve dosya metniyle tek bir markdown'da birleştirilir. Ana modele (36B) **yalnızca metin** gider — vision yükü olmaz, 16GB'da çökme yaşanmaz.

Kurulum: `ollama pull qwen3-vl:8b`. Küçük model çağrıları tek GPU sırasında çalışır; yükleme biraz sürebilir.

### Doğrudan multimodal (alternatif, riskli)

`IMAGE_TO_TEXT=false` + `ENABLE_IMAGE_ANALYSIS=true` iken görseller doğrudan ana modele görüntü olarak gider. 16GB VRAM'de vision encoder sığmayıp runner çökebilir; `NUM_GPU_MULTIMODAL`, `MAX_IMAGES_PER_FILE`, `IMAGE_MAX_EDGE` ile yük düşürülebilir ama kırılgandır.

Yüklenen ham dosya `data/users/<kullanıcı>/files/<sohbet>/` altında saklanır. `/api/health` çıktısındaki `extractors` markitdown/pymupdf/pillow kurulu mu gösterir.

## Mimari

```
İnternet (sabit IP + modemde açık 443)
   │ HTTPS
   ▼
Caddy (TLS + reverse proxy)
   │ 127.0.0.1:9000
   ▼
FastAPI (auth + sohbet + web arayüzü)
   │ 127.0.0.1:11434
   ▼
Ollama  ← DIŞARI KAPALI
```

## Kurulum (Windows)

1. **Python 3.10+** kurulu olsun. Ollama çalışıyor olsun (`ollama serve`).
2. `set_env.example.bat` dosyasını `set_env.bat` olarak kopyalayın, doldurun. Özellikle `JWT_SECRET` için kalıcı bir anahtar üretin:
   ```
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
3. Başlatın:
   ```
   call set_env.bat && run.bat
   ```
   İlk çalıştırmada sanal ortam kurulur ve bağımlılıklar yüklenir.
4. Tarayıcıda `http://127.0.0.1:9000` — kayıt olup test edin. (Port `set_env.bat` içindeki `PORT` ile değişir; Caddyfile ile aynı olmalı.)

## Dışarıdan erişim (sabit IP)

1. **Caddy** indirin (`caddy.exe`): https://caddyserver.com/download
2. `Caddyfile` içinden uygun seçeneği aktif edin:
   - **Domain varsa (önerilen):** Seçenek A — Let's Encrypt ile gerçek sertifika, tarayıcı uyarısı yok.
   - **Domain yoksa:** Seçenek B — `tls internal` self-signed. Çalışır ama tarayıcı "güvenli değil" uyarısı verir.
3. Caddy'yi yönetici olarak çalıştırın:
   ```
   caddy run --config Caddyfile
   ```
4. **Modem:** yalnızca **443** portunu bu makineye yönlendirin. **11434 (Ollama) açılmaz.**
5. Windows Güvenlik Duvarı: 443'e izin verin.

## Güvenlik notları

- FastAPI yalnızca `127.0.0.1`'i dinler; dışarıya sadece Caddy bakar.
- 3 kullanıcıyı ekledikten sonra `ALLOW_REGISTRATION=false` yapıp kaydı kapatın.
- `JWT_SECRET`'i gizli tutun; değişirse tüm oturumlar düşer.
- `data/` klasörünü düzenli yedekleyin (tüm sohbetler orada).

## Ayarlar (set_env.bat)

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `JWT_SECRET` | — | **Zorunlu.** Sabit gizli anahtar |
| `MODEL_NAME` | qwen3.6:35b-a3b-q4_K_M | Ollama model adı |
| `NUM_CTX` | 32768 | Modele giden bağlam penceresi (16GB VRAM için güvenli) |
| `MAX_CHAT_TOKENS` | 250000 | Sohbet başına saklama sınırı |
| `ALLOW_REGISTRATION` | true | Yeni kayıt açık/kapalı |
| `ENABLE_COMPACTION` | true | Otomatik özetleme açık/kapalı |
| `SUMMARY_RESERVE` | 1500 | Özet için pencerede ayrılan token |
| `COMPACT_KEEP_RECENT` | 4 | Özetlenmeden ham kalacak en yeni mesaj sayısı |

### Otomatik kompaktlama (özetleme)

Sohbet `num_ctx` penceresini aştığında en eski mesajlar modelin kendisiyle özetlenir; bu "sürekli özet" pencerenin başına sistem bağlamı olarak eklenir. Böylece 250k'ya kadar uzun sohbetlerde model eski kısmı unutmaz, yine de pencere küçük ve hızlı kalır. Arayüzde sohbet özetlenince "⧉ özetli" rozeti görünür. Özetleme tek GPU sırasında, yanıttan önce çalışır (turbaşına en fazla bir ek model çağrısı).

### num_ctx ve VRAM

35B-A3B Q4 ağırlıkları ~21 GB; 16 GB VRAM'e tam sığmaz, fazlası 80 GB RAM'e offload olur (MoE olduğu için hız kabul edilebilir). 250k **saklama** sınırıdır; modele giden aktif pencere `NUM_CTX`'tir. Daha uzun bağlam için Ollama'da KV cache quantization açın:

```
set OLLAMA_KV_CACHE_TYPE=q8_0
```
ardından `NUM_CTX=65536` deneyin.

## Görsel üretim (ComfyUI)

Tamamen yerel görsel üretim hattı: isteğiniz (her dilde) ret davranışı kaldırılmış bir LLM ile hedef modelin üslubunda detaylı bir İngilizce prompt'a çevrilir, ardından Windows ana makinede çalışan ComfyUI görseli üretir. Hem sohbet içinden (`generate_image` aracı) hem de ayrı **Stüdyo** sayfasından (`/studio`) kullanılır. ComfyUI, Ollama gibi ana makinede çalışır; container ona `host.docker.internal:8188` üzerinden erişir.

> **UYARI: ComfyUI'yi asla Caddy'ye/internete açmayın (kimlik doğrulaması yoktur).** Yalnızca `127.0.0.1:8188`'de dinler. Projenin önündeki ters vekil (ana makinedeki Caddy veya benzeri) ve modem/güvenlik duvarı 8188'i hiçbir şekilde dışarı yönlendirmemelidir; yönlendirilirse internetteki herkes makinenizde görsel (ve ComfyUI üzerinden dosya/node) işlemleri çalıştırabilir.

### Kurulum

Önce model indiricisinin ihtiyaç duyduğu `huggingface_hub` paketini kurun: `.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` (kurulmamışsa betik indirmeye başlamadan hata verir). Sonra:

```
powershell -ExecutionPolicy Bypass -File scripts\setup_comfyui.ps1
```

Betik (varsayılan `C:\AI`, `-Root` ile değişir) ComfyUI portable sürümünü, custom node'ları (ComfyUI-GGUF, Impact Pack, Impact Subpack) ve `scripts\comfy_models.json` manifest'indeki modelleri indirir. Toplam yaklaşık **83 GB** (Qwen-Image 2.1 presetleri için ek ~32 GB) disk gerekir; uzun sürer ve yarıda kalırsa tekrar çalıştırmak yeterlidir (mevcut dosyalar atlanır). Yalnızca bazı presetler için: `.venv\Scripts\python.exe scripts\download_comfy_models.py --comfy-root C:\AI\ComfyUI_windows_portable\ComfyUI --only zimage`. Manifest'teki repo/dosya adlarını indirmeden doğrulamak için aynı komuta `--check` ekleyin.

Prompt üretici model ayrıca indirilmelidir (içerik politikasını uygular, standart / sansürlü bir model):

```
ollama pull qwen4:latest
```

### Başlatma

```
scripts\start_comfyui.bat
```

Bu komut bir konsol penceresi açar ve pencere kapanınca ComfyUI de kapanır. **Pencere açmadan** (arka planda) çalıştırmak için:

- Başlat: `scripts\start_comfyui_hidden.vbs` dosyasına çift tıklayın (ya da `powershell -File scripts\start_comfyui_hidden.ps1`). Zaten çalışıyorsa bir şey yapmaz, hazır olana kadar bekler.
- Durdur: `scripts\stop_comfyui.vbs` (yalnızca `127.0.0.1:8188`'i dinleyen ComfyUI sürecini kapatır).
- Log: `C:\AI\ComfyUI_windows_portable\comfyui.log` (20 MB'ı aşınca `.old` olur). Sorun olursa önce buna bakın.
- **Windows açılışında otomatik başlatma (pencere yok):** `powershell -File scripts\install_comfyui_autostart.ps1` bir zamanlanmış görev (`LocalAgent-ComfyUI`) kurar: oturum açılışında başlatır, sonra 5 dakikada bir sağlık kontrolü yapar ve çökmüşse yeniden başlatır (çalışıyorsa hiçbir şey yapmaz). Yönetici yetkisi gerekmez. Kaldırmak: `scripts\uninstall_comfyui_autostart.ps1`. Boşta ComfyUI ~1 GB RAM tutar, CPU kullanmaz; modeller her işten sonra VRAM'den boşaltılır. (Durdurmak için `stop_comfyui.vbs`; 5 dk içinde görev tekrar başlatır — kalıcı durdurmak için önce görevi kaldırın.)


ComfyUI yalnızca `127.0.0.1:8188`'de başlar (`COMFY_ROOT` ortam değişkeniyle kurulum klasörü değiştirilebilir). Uygulamayı kullanmadan önce açık olmalıdır; kapalıysa Stüdyo "Görsel motoru çalışmıyor" uyarısı gösterir. Doğrulama: `curl http://127.0.0.1:8188/system_stats`.

### Ayarlar

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `COMFY_HOST` | `http://host.docker.internal:8188` (docker-compose) / `http://127.0.0.1:8188` (doğrudan çalıştırma) | ComfyUI adresi |
| `IMAGE_PROMPT_MODEL` | `qwen4:latest` | İsteği prompt'a çeviren Ollama modeli |
| `IMAGE_GEN_ENABLED` | `true` | `false` yapılırsa görsel üretim tamamen kapanır (API ve sohbet aracı) |

Docker kullanıyorsanız bu değerleri `.env` dosyasına yazın; `COMFY_HOST` ve `IMAGE_PROMPT_MODEL` `docker-compose.yml` içinden, `IMAGE_GEN_ENABLED` `.env` üzerinden container'a geçer. Doğrudan çalıştırmada `set_env.bat` kullanılır (bkz. `set_env.example.bat`).

### Presetler

| Preset | Ne için | Model | Not |
|---|---|---|---|
| `zimage` | Hızlı, gerçekçi fotoğraf | Z-Image-Turbo bf16 (Qwen3-4B, Flux VAE) | 8 adım; günlük kullanım için en hızlısı |
| `qwen` | Görselde yazı, poster, tabela, karmaşık çok nesneli sahne | Qwen-Image-2512 Q8_0 GGUF + Lightning 8-step LoRA | CPU offload gerekir; çözünürlük daha yüksek |
| `qwen21` | En yüksek kalite, doğal 2K, güçlü yazı çizimi | Qwen-Image 2.1 (7B, bf16) + Qwen3-VL 8B kodlayıcı | 25 adım. **Kalite kademeleri çözünürlüktür:** Hızlı ~1 MP, Kaliteli ~2.25 MP, Maksimum ~4 MP (refine/yüz/büyütme aşaması yok). Lisans: yalnız ticari olmayan kullanım |
| `juggernaut` | Sinematik, gerçekçi fotoğraf; SDXL LoRA'ları | Juggernaut XL v9 (SDXL, tek dosya checkpoint, ~7 GB) | 35 adım, negatif prompt destekler, uzun yazı çizemez. `auto` yalnız adı geçerse seçer. Lisans: CreativeML OpenRAIL-M; ücretli API hizmeti olarak sunmak ayrıca izin ister |

Stüdyo'da preset `auto` seçilirse prompt üretici isteğe göre seçer (yazı/poster/karikatür/karmaşık sahne veya en yüksek kalite → `qwen21`, diğerleri → `zimage`).

### Video üretimi (LTX-2.5)

Stüdyo'dan ya da sohbetten (`generate_video` aracı) kısa, **sesli** video (H.264 MP4, 24 fps) üretilir; metinden ya da bir görselden başlanabilir (görsel ilk kare olur, en-boy ondan gelir). Süre 3, 5 veya 10 saniye; kalite `fast` (~0,4 MP) ya da `quality` (~0,9 MP). Görsel işleriyle aynı kuyruğu kullanır, bir video dakikalar sürebilir. Görsel API'si ve MCP videoyu desteklemez.

Model varsayılan kuruluma dahil değildir (~40 GB). LTX-2.5 deposu lisans onayı ister: [huggingface.co/Lightricks/LTX-2.5](https://huggingface.co/Lightricks/LTX-2.5) sayfasında koşulları kabul edip `HF_TOKEN` ayarlayın, sonra:

```
.venv\Scripts\python.exe scripts\download_comfy_models.py --comfy-root C:\AI\ComfyUI_windows_portable\ComfyUI --only ltx25
```

İzin: görsel üretim yetkisi olan kullanıcılarda varsayılan olarak açıktır; Ayarlar → Kullanıcılar → ⋯ → "İzinli modeller" listesinden (`ltx25`) kapatılabilir.

### İçerik politikası

İçerik kuralları tek pakettedir: `server/safety/`. Denetim LocalAgent sunucusunda, istek ComfyUI'ye gitmeden önce yapılır; ComfyUI ayarları ve iş akışları değişmez.

- **18 yaş altı:** reşit olmayan ya da yaşı belirsiz kişilerle cinsel içerik, admin dahil hiçbir rolde kabul edilmez (`minors.py`).
- **Cinsel içerik:** yalnızca admin rolü isteyebilir; diğer kullanıcıların isteği reddedilir. Yüklenen fotoğraflara dayanan işlerde admin'e de kapalıdır.
- **Denetim:** önce terim listeleri (`terms.py`), sonra yardımcı modelle anlam denetimi (`classifier.py`). Yardımcı model yanıt vermezse terim listesine takılan cinsel istekler admin için de reddedilir.
- Rol kuralları ve kullanıcıya gösterilen mesajlar `policy.py`, üretim ve model izinleri `permissions.py` içindedir.

### Görsel depolama

Üretilen görseller yalnızca proje içindeki `data/images/<kullanıcı_id>/` altında tutulur. ComfyUI'nin kendi `output/localagent` klasörüne yazdığı kopya, görsel alındıktan sonra silinir. ComfyUI çıktı klasörü otomatik bulunur (`COMFY_MODELS_DIR`'in yanındaki `output` ya da `C:\AI\ComfyUI_windows_portable\ComfyUI\output`); farklıysa `COMFY_OUTPUT_DIR` ile verin.

### Kalite seviyeleri

| Seviye | Ne yapar |
|---|---|
| `fast` | Yalnızca temel üretim |
| `quality` (varsayılan) | Temel üretim + 1.5× büyütüp ikinci geçiş + yüz detaylandırma (FaceDetailer) |
| `max` | `quality` + 4x-UltraSharp ile büyütme (net 2×) |

Bellek yetmezse (OOM) iş bir kez tekrar denenir, olmazsa bir alt kalite seviyesine düşürülür.

### Kullanıcı yetkileri

Görsel, düzenleme ve video üretimi tüm rollere açıktır. Admin, **Ayarlar → Kullanıcılar** sayfasından tek tek kullanıcıları kapatabilir:

- **Görsel üretim** (`can_generate_images`): Stüdyo sayfası ve sohbetteki `generate_image`, `edit_image`, `generate_video` araçları.

Cinsel içerik izni kişiye verilemez, yalnızca admin rolüne aittir. Reddedilen istekler denetim kaydına (`image_blocked`) nedeniyle yazılır.

Üretilen görseller `data/images/<kullanıcı_id>/` altında saklanır.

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

**Model izinleri:** Ayarlar → Kullanıcılar → ⋯ → "İzinli modeller". Varsayılan: tüm modeller açık; admin kullanıcı başına liste kısıtlayabilir. Stüdyo, sohbet aracı, MCP ve API aynı kuralı uygular.

**Disk kullanımı (Ayarlar → Modeller → Disk):** `.env` içine `COMFY_MODELS_HOST_DIR=C:/AI/ComfyUI_windows_portable/ComfyUI/models` ekleyin (salt-okunur bağlanır); verilmezse sayfa yalnızca ComfyUI ad listesini gösterir.

## İstek kuyruğu (GPU kapısı)

Tek GPU'yu paylaşan ağır istekler (web sohbet, OpenAI uyumlu API, MCP `derin_analiz`, görsel işleri, dahili özet/embedding) **geliş sırasıyla** çalışır:

- **Aynı büyük model** birlikte çalışır (örn. OpenCode alt ajanları birbirini beklemez).
- **Farklı büyük model** ya da **görsel işi** sırayla bekler; çalışan bir API modeli varken görsel işi `waiting_gpu` aşamasında bekler.
- Küçük modeller (`BIG_MODEL_MIN_GB` altı), uzak Ollama bağlantıları ve `SEQUENTIAL_MODEL_LOADING=false` iken model istekleri sıraya girmez.
- API/MCP isteği sırada en çok `GATE_QUEUE_TIMEOUT_S` (vars. **300 sn**) bekler; dolarsa akışsız istek `503` + `Retry-After: 30` (`{"error":{"type":"queue_timeout"}}`), akışlı istek hata olayı alır. Beklerken akışlı isteklere her `GATE_KEEPALIVE_S` (vars. 15 sn) saniyede bir `: sirada` yorum satırı gider. Bu süre yalnız **sıra beklemeyi** sınırlar, üretimin süresini değil. Web sohbet ve görsel işleri süresiz bekler.
- Durum: `GET /api/v2/health` → `model_gate` (`active`, `waiting`, `api_models`).

## Aider / uzak vibe coding

Linux Mint (veya başka bir uzak makine) üzerinde Aider ile kendi modellerine
uzaktan kod yazdırmak için `api.rorcun.com/v1` OpenAI-compatible endpoint'i
kullanılabilir. Detaylı kurulum için bkz. `AIDER_SETUP.md`.

## Klasör yapısı

```
server/    FastAPI backend (main, auth, chat, storage, queue, security, config)
web/       Tek sayfa arayüz (index.html, app.js, style.css)
data/      users.json + data/users/<kullanıcı>/chat_<id>.json
caddy/     Caddyfile ve sertifika deposu
run.bat    Windows başlatma
AIDER_SETUP.md  Aider ile uzak vibe coding rehberi
```

## Test edildi

- Kayıt/giriş/yetkilendirme, yanlış şifre reddi, çift kayıt reddi
- Sohbet oluştur/listele/getir/sil
- Token sayımı + kayan pencere seçimi
- SSE streaming + asistan yanıtının diske kaydı
#   T u r k i s h I M E 
 
 

## Ana makine: Wake-on-LAN ile açma, boştayken kapatma

LLM'lerin çalıştığı Windows ana makine (192.168.1.100) her zaman açık olmak zorunda değil:

- **Açıksa** istekler her zamanki gibi gider; makineye hiç dokunulmaz ve **otomatik kapatılmaz**.
- **Kapalıysa** LLM gerektiren ilk istekte (sohbet mesajı, `/v1`, Ollama proxy, görsel, çeviri, RAG…)
  sunucu sihirli paket yollar ve Ollama yanıt verene kadar bekler (`WOL_WAKE_TIMEOUT_S`, vars. 240 sn;
  süre dolarsa 503). Sohbet listesi, giriş, ayarlar gibi istekler makineyi uyandırmaz.
- Makine **WoL ile açıldıysa** ve son istekten/GPU işinden/arka plan üretiminden bu yana
  `WOL_IDLE_SHUTDOWN_S` (vars. 30 dk) geçtiyse kapatma istenir. Ana makinedeki ajan 3 dk geri sayar:
  - Makine **kullanılıyorsa** (oturum açık, kilitsiz, son klavye/fare < 10 dk) ekranda geri sayımlı
    **"Kapatmayı iptal et"** penceresi çıkar. İptal edilirse makine kullanıcıya geçmiş sayılır ve bir
    sonraki WoL uyandırmasına kadar otomatik kapatılmaz.
  - **Kullanılmıyorsa** hiçbir bildirim görünmez; 3 dk sonra kapanır.
  - Geri sayım sırasında yeni istek gelirse kapatma iptal edilir.

Durum: `GET /api/v2/health` → `host_power`.

### Kurulum

**Ana makine (Windows, yönetici PowerShell):**

1. `llm-makinesi-ayarlari.ps1` (ağ kartında WoL, Hızlı Başlatma kapalı) — BIOS'ta da "Wake on LAN /
   Power On By PCI-E" açık, "ErP" kapalı olmalı.
2. `powershell -ExecutionPolicy Bypass -File scripts\install_guc_yonetimi.ps1` — oturum açılışında
   bildirim yardımcısını (`scripts\guc_bildirim.vbs`) başlatan görevi kurar, Strata Agent'ı yeni
   `/power/*` uçlarıyla yeniden başlatır ve kapatma yetkisini doğrular.

**Sunucu (`.env`):**

```
WOL_ENABLED=true
WOL_MAC=D8:43:AE:61:05:20
# WOL_BROADCAST=255.255.255.255      # gerekirse 192.168.1.255 ekleyin (virgülle)
# WOL_IDLE_SHUTDOWN_S=1800
# WOL_SHUTDOWN_DELAY_S=180
```

Sonra `docker compose up -d --build`. Uygulama Docker köprü ağında olduğundan yayın paketi LAN'a
çıkamaz; paketi host ağındaki **`wol-relay`** servisi (`scripts/wol_relay.py`) gönderir — uygulama
`data/wol/uyandir.json` dosyasına istek yazar, relay bunu görünce yayınlar (port açmaz). Elle deneme:
`docker exec localagent-wol-relay python /app/wol_relay.py D8:43:AE:61:05:20`.

Not: ComfyUI oturum açılışında başlar; WoL ile oturum açılmadan uyanan makinede görsel üretimi için
ComfyUI'nin de açılışta (oturumsuz) başlaması gerekir.
