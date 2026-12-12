# GPU İstek Kuyruğu (Model-Benzeşimli Kapı) — Tasarım

Tarih: 2026-10-04 · Durum: **tasarım onaylandı** (3 bölüm); belge incelemesi ve uygulama planı bekliyor, kod yazılmadı
İlgili: `server/services/model_gate.py` (bugünkü büyük model sırası), `2026-10-03-image-api-and-storage-design.md` (görsel API'si)

## Amaç

Tek GPU'yu (16 GB) paylaşan tüm ağır isteklerin (web sohbet, OpenAI uyumlu API, Ollama proxy, MCP `derin_analiz`, görsel işleri, dahili özet/embedding) **çakışmadan, geliş sırasıyla** çalışması. Bugün API ve MCP istekleri kasıtlı olarak sıra dışında (`model_gate.py` başındaki "API istisnası"); bu yüzden büyük bir API modeli açıkken görsel işi ComfyUI'yi belleğe sığmadan başlatabiliyor, farklı büyük modeller Ollama'da sürekli takas olabiliyor.

## Sabit kararlar

| Konu | Karar |
|---|---|
| Sorun | GPU çakışması (taşma/kötüye kullanım koruması ve görünürlük bu işin hedefi değil; görünürlük için yalnızca `stats()` genişler) |
| Sıra | **FIFO**; öncelik sınıfı yok |
| Yaklaşım | **Model-benzeşimli kapı**: aynı büyük model birlikte çalışır, farklı büyük model/görsel sırayla bekler |
| Kapsam | Yalnızca **yerel** Ollama (`conn.is_local`) ve **büyük** modeller (`BIG_MODEL_MIN_GB`, bilinmeyen boyut = büyük). Küçük modeller ve uzak bağlantılar sıraya girmez |
| Bekleme süresi | API/MCP: en çok `GATE_QUEUE_TIMEOUT_S` (**300 sn**). Yalnız **sıra beklemeyi** sınırlar; üretimin süresi sınırsız kalır. Web sohbet, dahili çağrılar, görsel işleri: süresiz (bugünkü gibi) |
| Kilitlenme | Süre aşımı kırar: akışsız 503 + `Retry-After: 30`; akışta hata olayı + `[DONE]` |
| MCP | `derin_analiz` uygulamanın `/api/v2/openai/v1/chat/completions` ucuna gider (kuyruğa girer); `modelleri_listele` doğrudan kalır |
| Kalıcılık | Bellekte. HTTP istekleri yeniden başlatmada zaten kopar; görsel işleri DB'de kalmaya devam eder |

## 1) Çekirdek kapı (`server/services/model_gate.py`)

Tek bir **FIFO bekleme listesi** ve **aktif talepler** kümesi. Talep türleri:

- `model(ad)` — büyük, yerel model. `internal()`, API ve proxy istekleri kullanır.
- `image` — ComfyUI işi; hiçbir talebe uyumlu değil (tek başına çalışır).
- Talepsiz geçenler: küçük modeller, uzak bağlantılar, `SEQUENTIAL_MODEL_LOADING` kapalıyken `model` talepleri (görsel talebi bugünkü gibi her zaman uygulanır).

**Verme kuralı:** yeni talep yalnızca (1) önünde bekleyen yoksa **ve** (2) aktif taleplerin hepsiyle uyumluysa hemen verilir; aksi halde bekleme listesinin sonuna girer. Uyumluluk: aynı normalize edilmiş büyük model = uyumlu; farklı büyük model ya da `image` = uyumsuz. Bir talep bırakılınca (ya da bekleyen iptal olunca) liste baştan taranır ve uyumlu oldukları sürece sıradaki talepler verilir; ilk uyumsuzda durulur. Böylece aç kalma olmaz: X aktifken Y bekliyorsa yeni X istekleri Y'nin arkasına girer.

**Boşaltma adımı korunur.** Aktif küme değişip yeni bir model/görsel dönemi başlarken (boş ya da farklı modelden `model(Y)`'ye geçiş) bugünkü `_evict_other_big` bir kez çalışır: Y dışındaki boştaki büyük modeller `keep_alive=0` ile çıkarılır ve `/api/ps`'ten düşmeleri beklenir (`MODEL_UNLOAD_TIMEOUT`). Aynı döneme katılan diğer `model(Y)` talepleri bu adımın bitmesini bekler. `image` döneminde tüm büyük Ollama modelleri çıkarılır. `keep=` (orkestratör model) bugünkü gibi boşaltılmaz.

**Arayüz (özet):**
- `async with claim(model, *, kind="model", timeout=None, keep=None)` — bekler, verilir, bırakır. Süre aşımında `GateTimeout`.
- `internal(model, keep=None)` ve `image()` bu arayüzün üzerinde ince sarmalayıcılar (süresiz).
- `api_use(model, *, local=True)` — süre aşımlı talep (`GATE_QUEUE_TIMEOUT_S`); `local=False` ise talepsiz geçer.
- `acquire(model, *, timeout) -> Lease` + `Lease.release()` — Ollama proxy'nin akış ömrünü yönetmesi için (bugünkü `ApiLease`'in yerini alır).
- `stats()` — `{"busy", "api_models", "active": [{kind, model, since_s}], "waiting": [{kind, model, waited_s}]}`; mevcut `api_models` anahtarı (`models.py` kullanıyor) korunur.

**Güvenlik kuralları:** talep her çıkış yolunda (`finally`, iptal, istisna) bırakılır; bekleyen iptal olunca sıradan çıkarılır ve sıradakiler yeniden değerlendirilir; bırakma tekrar çağrılabilir (idempotent).

## 2) Bağlantı noktaları

**`server/routers/ollama_openai.py`** — 4 `api_use(...)` yeri (akışlı/akışsız sohbet, `/completions`) `local=conn.is_local` ile yeni kurala geçer. Akışlı yolda talep jeneratörün içinde alınmaya devam eder (başlık gitmiş olur); beklerken her `GATE_KEEPALIVE_S` (15 sn) saniyede bir SSE yorum satırı (`: sirada`) gönderilir (standart SSE istemcileri yok sayar; proxy boşta kesmesini önler). Süre aşımında akışta `{"error": {"type": "queue_timeout", ...}}` olayı + `[DONE]`; akışsızda `503` + `Retry-After: 30`.

**`server/routers/ollama_proxy.py`** — `ApiLease(model)` (istek gönderilmeden önce senkron) yerine `await model_gate.acquire(...)`; `lease.release()` bugünkü yerlerde kalır. Aynı süre aşımı davranışı (akıştan önce olduğu için gerçek 503).

**`mcp/ollama_mcp.py` — `derin_analiz`** — `LOCALAGENT_API_BASE` + `LOCALAGENT_API_KEY` ile uygulamanın OpenAI uyumlu ucuna akışsız istek (`model = MCP_REASONER_MODEL`, vars. `gpt-oss:120b`). Anahtar yoksa `generate_image` ile aynı biçimde "yapılandırılmamış" metni; 503/401 gibi hatalar metin olarak döner. Doğrudan Ollama'ya sessiz geri dönüş yoktur (kuyruğu atlar). `_chat`/`_resolve_connection` yalnız `modelleri_listele` için kalır (`_chat` kalkar). `keep_alive` artık uygulamanın API tavanıyla (`API_KEEP_ALIVE`, vars. 2 dk) belirlenir; `MCP_KEEP_ALIVE` kullanılmaz hale geldiği için kod ve README'den kaldırılır; derin analizin hangi bağlantıya gideceğine uygulamanın API'si karar verir. `OLLAMA_CONNECTION_ID` yalnız `modelleri_listele` için kalır. Panelden başlatılan relay konteyner içinde çalıştığı için `.env`'e `LOCALAGENT_API_KEY` eklenmelidir (varsayılan taban adres `http://127.0.0.1:9000`).

**`server/chat.py`, `routers/models.py`, `routers/rag.py`, görsel hattı** — `internal()` ve `image()` imzaları aynı kalır; çağıran kodda değişiklik gerekmez. `queue.slot()` (web üretim semaforu) ve `image_jobs` (kalıcı tek işçi) değişmez.

**Davranış değişiklikleri:** (1) API/MCP istekleri artık sıraya girer; (2) aynı büyük modele gelen dahili çağrılar (örn. iki özet) birbirini beklemez (bugün `_lock` yüzünden sırayla çalışıyorlar); (3) çalışan bir API modeli varken görsel işi `waiting_gpu` aşamasında bekler; (4) `derin_analiz` `LOCALAGENT_API_KEY` ister.

## 3) Ayarlar ve hata yönetimi

| Ayar | Varsayılan | Anlam |
|---|---|---|
| `GATE_QUEUE_TIMEOUT_S` | `300` | API/MCP isteğinin sırada en çok bekleyeceği süre |
| `GATE_KEEPALIVE_S` | `15` | Akışlı isteklerde bekleme sırasında SSE yorum satırı aralığı |
| `SEQUENTIAL_MODEL_LOADING` | `true` (mevcut) | Kapalıyken `model` talepleri sıraya girmez; `image` bugünkü gibi her zaman uygulanır |

| Durum | Davranış |
|---|---|
| Süre aşımı (akışsız) | `503`, `Retry-After: 30`, OpenAI biçiminde `{"error":{"message":"Sırada bekleme süresi doldu...","type":"queue_timeout"}}` |
| Süre aşımı (akışlı) | SSE hata olayı + `[DONE]` |
| İstemci beklerken vazgeçer | Sıradan çıkar, talep sızmaz, sıradakiler ilerler |
| Ollama boyut bilgisi alınamaz | Büyük sayılır (bugünkü güvenli taraf kuralı) |
| Boşaltma `MODEL_UNLOAD_TIMEOUT` içinde bitmez | Uyarı loglanır, devam edilir (bugünkü davranış) |

## 4) Test stratejisi

Gerçek Ollama gerektirmeyen birim/entegrasyon testleri (sahte zaman, `asyncio.Event`, `httpx.MockTransport`):

- **Kapı çekirdeği:** FIFO sırası; aynı modelin birlikte çalışması; farklı model/görselin beklemesi; aç kalmama (X aktif, Y bekliyor, yeni X Y'nin arkasında); küçük modelin ve `local=False`'un talepsiz geçmesi; bekleyenin iptali sıradan çıkarması ve sıradakini uyandırması; zaman aşımı → `GateTimeout` ve sıra temizliği; istisna/iptalde bırakma; `stats()` şekli ve `api_models` uyumu; boşaltma adımının dönem başına bir kez, `keep=` ile çağrılması.
- **API uçları:** iki farklı büyük model eşzamanlı istenince ikincisinin birincinin akışı bitince başlaması; aynı modelin eşzamanlı çalışması; uzak bağlantının atlanması; akışsız 503 + `Retry-After`; akışta hata olayı; beklerken `: sirada` satırı; istemci kopunca yuvanın boşalması; Ollama proxy yolunda aynıları.
- **`derin_analiz`:** isteğin `LOCALAGENT_API_BASE`'e Bearer ile gitmesi, `stream=false` ve doğru model; anahtar yoksa metin; 503/401 metin; doğrudan Ollama çağrısı olmaması.
- **Görsel:** `image()` aktif API talebinin arkasında bekler (`waiting_gpu`); API talebi görselin arkasında bekler.
- **Regresyon:** `tests/test_model_gate_image.py` ve `ollama_openai`/proxy testleri yeni kurala güncellenir; tam paket geçmeli.
- **Canlı deneme** (geçici örnek, gerçek Ollama + ComfyUI): `gpt-oss:20b` + `gemma4:26b` eşzamanlı istek; API akışı sürerken görsel işi. `/api/ps` ve `stats()` ile gerçekten sırayla çalıştıkları doğrulanır.

## Riskler

1. **Kilitlenme/yavaşlama:** bir istemci bir model isteği açıkken paralel olarak farklı bir model isterse ikincisi, birincisi bitene ya da 300 sn'ye kadar bekler; sonra 503 alır. Süre aşımı kırar; o ajan paralel işlerde yavaşlar (kasıtlı).
2. **Uzun istek herkesi bekletir:** yavaş bir 120B isteği (veya soğuk yükleme) süresince farklı modeller ve görsel işleri sırada kalır; API/MCP istekleri 300 sn sonra 503 alır, web sohbet ve görsel işleri süresiz bekler. Tek/iki kullanıcılı kullanım için kabul edildi.
3. **Sızıntı:** talep bırakılmazsa kapı kilitlenir; bu yüzden `finally`/iptal testleri zorunlu.
4. **Bekleme sırasında başlık gitmiş olması:** akışlı istemci 200 görür ve içerik bekler; `: sirada` satırları ve süre aşımı olayı bunu yönetir.
5. **Bellekte tutuluyor:** yeniden başlatmada bekleyen API istekleri kaybolur (bağlantıları zaten kopar).

## Kapsam dışı

Öncelik sınıfları, kullanıcı/anahtar başına adalet ve kota, bekleyen HTTP istekleri için kalıcılık, yeni panel ekranı (yalnız `stats()` JSON'u), uzak bağlantılar için sıra, `modelleri_listele` için sıra.

## Açık noktalar

Yok. (Belge incelemesinde çıkanlar buraya eklenir.)
