"""Merkezi ayarlar. Ortam degiskenleriyle override edilebilir."""
import json
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# Veri klasoru (env ile tasinabilir; varsayilan proje/data)
DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
USERS_DIR = DATA_DIR / "users"
USERS_FILE = DATA_DIR / "users.json"
WEB_DIR = BASE_DIR / "web"
# React (Vite) build çıktısı. Varsa SPA buradan servis edilir.
WEB_DIST = WEB_DIR / "dist"

# Klasorlerin var oldugundan emin ol
DATA_DIR.mkdir(parents=True, exist_ok=True)
USERS_DIR.mkdir(parents=True, exist_ok=True)

# --- Ollama ---
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")
MODEL_NAME = os.getenv("MODEL_NAME", "gpt-oss:20b")

# Ozetleme (sohbet ozeti + otomatik kompaktlama) icin model.
# Bos birakilirsa ana model (MODEL_NAME / kullanici tercihi) kullanilir.
# Kucuk/hizli, cok dilli (Turkce) bir model onerilir (orn. gemma4:12b).
SUMMARY_MODEL = os.getenv("SUMMARY_MODEL", "gemma4:12b")

# RAG icin embedding modeli (Ollama tag'i). Proje belge aramasinda kullanilir;
# silinirse RAG sessizce devre disi kalir (panelde "yardimci" olarak gorunur).
# Model degisirse eski vektorler uyumsuz olur: belgeler yeniden yuklenmelidir.
EMBED_MODEL = os.getenv("EMBED_MODEL", "qwen3-embedding:0.6b")

# Web aramasi (SADE hatti):
#   * Tool destekli model  → arama karari + sorguyu ANA MODEL verir (native
#     function calling; ayrica ara-model cagrisi YOK).
#   * Tool desteksiz model → buton acikken kullanici metniyle DOGRUDAN
#     DuckDuckGo aramasi yapilir, sonuc baglama eklenir. Ara model yok.
# Eski WEBSEARCH_AUTO / WEBSEARCH_SUMMARIZE / WEBSEARCH_INTENT_MODEL
# kaldirildi (her turda kucuk model yuklenmesi = GPU takasi = yavaslik).

# --- Hız / model yerleşimi ---
# Ollama keep_alive: üretim bitince modelin bellekte ne kadar kalacağı.
# Varsayılan (5m) soğuk başlatmalara yol açar. Ana model için uzun tutun.
# "-1" = süresiz. Örn: "30m", "2h".
KEEP_ALIVE = os.getenv("KEEP_ALIVE", "30m")
# Yardımcı modeller (özet/başlık/rerank/intent) için keep_alive.
HELPER_KEEP_ALIVE = os.getenv("HELPER_KEEP_ALIVE", "10m")
# Buyuk model sirasi (bkz. services/model_gate.py): buyuk modeller birbirini
# bekler; farkli buyuk model gerekiyorsa bostaki onceki buyuk model bosaltilir.
# Kucuk modeller (embedding, 7B yardimcilar) eskisi gibi serbest calisir.
SEQUENTIAL_MODEL_LOADING = os.getenv("SEQUENTIAL_MODEL_LOADING", "true").lower() == "true"
# Bu boyuttan (GB, diskteki model boyutu) buyuk modeller "buyuk" sayilir.
BIG_MODEL_MIN_GB = float(os.getenv("BIG_MODEL_MIN_GB", "10"))
# Yardimci (companion) model keep_alive'i: orkestrator bellekte kalir, yardimci
# is biter bitmez cikar ("0" = hemen).
SUB_MODEL_KEEP_ALIVE = os.getenv("SUB_MODEL_KEEP_ALIVE", "0")
# Bosaltmanin /api/ps'te gorulmesi icin uyari esigi (sn). Asilirsa uyari yazilir ve
# bosaltma istegi yinelenir; yeni model eskisi cikmadan YUKLENMEZ.
MODEL_UNLOAD_TIMEOUT = float(os.getenv("MODEL_UNLOAD_TIMEOUT", "30"))
# Eski modelin bellekten cikmasi icin azami bekleme (sn). Asilirsa yeni model talebi
# hata ile reddedilir (ust uste yukleme yerine).
MODEL_UNLOAD_MAX_WAIT = float(os.getenv("MODEL_UNLOAD_MAX_WAIT", "300"))
# API baglantisi (/v1, Ollama proxy, MCP relay): GPU kapisindan gecer (yerel Ollama);
# keep_alive bu tavani asamaz — is bitince model en gec bu sure icinde bosalir.
API_KEEP_ALIVE = os.getenv("API_KEEP_ALIVE", "2m")
# GPU kapisi (services/model_gate.py): API/MCP istegi sirada en cok bu kadar saniye bekler
# (sonra 503 + Retry-After); akisli isteklerde beklerken bu aralikta SSE yorum satiri gider.
GATE_QUEUE_TIMEOUT_S = float(os.getenv("GATE_QUEUE_TIMEOUT_S", "300"))
GATE_KEEPALIVE_S = float(os.getenv("GATE_KEEPALIVE_S", "15"))
# --- Strata (ana makinede ayri bir cikarim sunucusu; services/strata.py) ---
# Strata modelleri sohbette/API'de "strata/<ad>" olarak secilir. Strata, Ollama ile
# ayni GPU'yu ve ~24 GB RAM'i kullandigi icin GPU kapisi (model_gate) ikisini asla
# birlikte calistirmaz: Strata modeli gerektiginde Ollama'daki buyuk modeller
# bosaltilir ve Strata baslatilir; Ollama buyuk modeli / ComfyUI gerektiginde Strata
# durdurulur. Baslatma/durdurma ana makinedeki scripts/strata_agent.py uzerinden yapilir.
STRATA_ENABLED = os.getenv("STRATA_ENABLED", "true").lower() == "true"
# Strata sunucularinin adresi (port haric). Bos ise OLLAMA_HOST'un makinesi kullanilir
# (Docker'da host.docker.internal, yerelde 127.0.0.1).
def _host_of(url: str) -> str:
    from urllib.parse import urlparse
    u = urlparse(url)
    return f"{u.scheme or 'http'}://{u.hostname or '127.0.0.1'}"
STRATA_HOST = (os.getenv("STRATA_HOST") or _host_of(OLLAMA_HOST)).rstrip("/")
STRATA_AGENT_URL = (os.getenv("STRATA_AGENT_URL") or f"{STRATA_HOST}:11436").rstrip("/")
STRATA_TOKEN_FILE = Path(os.getenv("STRATA_TOKEN_FILE", str(DATA_DIR / ".strata_agent_token")))
# Model adi -> Strata profili (strata profile list) + portu. STRATA_MODELS_JSON ile degistirilebilir.
_DEFAULT_STRATA_MODELS = {
    "strata/qwen4": {"profile": "launch-qwen4", "port": 8082, "title": "Qwen 4 (Strata)",
                     "desc": "Strata motorunda Qwen4-35B-A3B: hızlı (≈100+ tok/sn), 128K bağlam, araç çağırma ve düşünme."},
    "strata/qwen4-sansursuz": {"profile": "launch-qwen4-sansursuz", "port": 8083,
                               "title": "Qwen 4 Sansürsüz (Strata)",
                               "desc": "Strata motorunda Qwen4-35B-A3B abliterated: 128K bağlam, araç çağırma ve düşünme."},
    "strata/qwen3.8-flash-next": {"profile": "launch-qwen3-8", "port": 8084,
                                  "title": "Qwen 3.8 Flash Next (Strata)",
                                  "desc": "Strata motorunda Qwen3.8-Flash-Next (IQ3_S): 128K bağlam, araç çağırma ve düşünme."},
}
try:
    STRATA_MODELS = json.loads(os.getenv("STRATA_MODELS_JSON", "")) or _DEFAULT_STRATA_MODELS
except Exception:
    STRATA_MODELS = _DEFAULT_STRATA_MODELS
# Yukleme/baslatmanin hazir olmasi icin azami bekleme (sn). Yukleme ~25 sn, ilk baslatma ~35 sn-3 dk.
STRATA_START_TIMEOUT = float(os.getenv("STRATA_START_TIMEOUT", "600"))
# Strata bu kadar saniye kullanilmazsa MODELI bosaltilir (RAM/VRAM bosalir, sunucu acik kalir;
# sonraki istek ~25 sn'de yeniden yukler). 0 = kapali.
STRATA_IDLE_STOP_S = float(os.getenv("STRATA_IDLE_STOP_S", "1800"))
# Strata'nin bagilam penceresi (yalniz bilgi/UI icin; motorun kendi --max-context'i gecerlidir).
STRATA_NUM_CTX = int(os.getenv("STRATA_NUM_CTX", "131072"))

# /v1 (OpenAI uyumlu) uclari icin varsayilan baglam penceresi. Oncelik:
# istekteki num_ctx > baglantinin num_ctx'i (panel) > API_NUM_CTX > model katalogu.
API_NUM_CTX = int(os.getenv("API_NUM_CTX", "131072"))

# Model basina API baglami (token). Oncelik: istemci num_ctx > bu sozluk > baglanti degeri > API_NUM_CTX.
# Web sohbet bundan etkilenmez (NUM_CTX). Degerler RTX 4070 Ti SUPER 16 GB'ta olculdu: baglam alani baştan
# ayrilir; gemma4 262144'e kadar cikar (26b'de 46 tok/sn olculdu). qwen4 (56B MoE, 36 GB) zaten kismen CPU'da
# calisir: baglami buyutmek KV onbellegini de CPU'ya tasir, bu yuzden 131072'de tutulur.
# qwen4-512k ayni agirliklarin 524288 baglamli Modelfile'idir (uzun-baglam API istemcileri icin).
_DEFAULT_API_MODEL_NUM_CTX = {
    "gpt-oss:20b": 131072,       # model azami
    "gemma4:12b": 262144,        # model azami
    "qwen4:latest": 131072,      # azami 1048576 (KV CPU'ya tasar)
    "qwen4-512k:latest": 524288, # Modelfile num_ctx
}


def _parse_model_ctx(raw: str | None, defaults: dict[str, int]) -> dict[str, int]:
    """API_MODEL_NUM_CTX ortam degiskenini (JSON nesnesi) varsayilanlarin ustune bindirir.

    Deger 0 = o modeli sozlukten cikar; negatif/ondalikli/metin degerler ve bozuk JSON sessizce yok sayilir.
    """
    out = dict(defaults)
    if not raw or not raw.strip():
        return out
    try:
        data = json.loads(raw)
    except ValueError:
        return out
    if not isinstance(data, dict):
        return out
    for name, val in data.items():
        if not isinstance(name, str) or isinstance(val, bool) or not isinstance(val, int):
            continue
        if val == 0:
            out.pop(name.strip(), None)
        elif val > 0:
            out[name.strip()] = val
    return out


API_MODEL_NUM_CTX = _parse_model_ctx(os.getenv("API_MODEL_NUM_CTX"), _DEFAULT_API_MODEL_NUM_CTX)
# /v1 isteklerinde Ollama yanitini bekleme siniri (saniye). 0 = sinirsiz.
API_READ_TIMEOUT = os.getenv("API_READ_TIMEOUT", "0")
# TÜM yardımcı model çağrılarında TEK sabit num_ctx kullanılır. Aynı model
# farklı num_ctx ile çağrılırsa Ollama runner'ı her seferinde yeniden başlatır
# (model reload = saniyeler). Bu değeri değiştirmeyin ya da hepsinde değiştirin.
HELPER_NUM_CTX = int(os.getenv("HELPER_NUM_CTX", "8192"))

# Modele gonderilen aktif baglam penceresi (GPU'ya gore kalibre).
# 16GB VRAM icin varsayilan 16384: 32k, agirliklari zaten tasan MoE modelde
# KV cache'i buyutup surucu taskmasini (shared GPU memory) agirlastiriyordu.
# OLLAMA_FLASH_ATTENTION=1 + OLLAMA_KV_CACHE_TYPE=q8_0 ile (bkz.
# ollama_hiz_ayarlari.bat) 32k tekrar denenebilir.
NUM_CTX = int(os.getenv("NUM_CTX", "16384"))
# Pencerede yanit uretimi icin ayrilan pay (tokens).
CTX_RESERVE = int(os.getenv("CTX_RESERVE", "2048"))

# Multimodal (gorselli) turlarda DAHA KUCUK baglam: vision encoder VRAM yer,
# buyuk KV cache ile birlikte 16GB'i asip runner cokmesine yol acar.
MULTIMODAL_NUM_CTX = int(os.getenv("MULTIMODAL_NUM_CTX", "8192"))
# Her gorsel icin pencerede ayrilan kaba token payi (vision token'lari).
IMAGE_TOKEN_EST = int(os.getenv("IMAGE_TOKEN_EST", "1300"))

# Toplam GPU VRAM (MB) — model bazli otomatik ayar (model_tuner) icin.
# 0 = nvidia-smi ile otomatik tespit denenir; o da yoksa tuning atlanir.
GPU_VRAM_MB = int(os.getenv("GPU_VRAM_MB", "0"))

# GPU'ya yuklenecek katman sayisi (num_gpu). 0 = Ollama otomatik karar versin.
# DUSURMEK = daha fazla katman RAM'e taşar (yavas ama VRAM'de bosluk acar).
NUM_GPU = int(os.getenv("NUM_GPU", "0"))
# Gorselli turlar icin ayri (daha dusuk) deger: vision encoder'a VRAM bosluk acar.
# 0 = NUM_GPU ile ayni. Cokme yasarsaniz buradan dusurun (orn. 20, 12, 8...).
# NOT: bu deger NUM_GPU'dan farkliysa Ollama her geciste modeli yeniden yukler (yavas).
NUM_GPU_MULTIMODAL = int(os.getenv("NUM_GPU_MULTIMODAL", "0"))

# --- Sohbet saklama ---
# Sohbet basina maksimum saklanan token (disk ust siniri).
MAX_CHAT_TOKENS = int(os.getenv("MAX_CHAT_TOKENS", "250000"))

# --- Auth ---
# Uretimde SABIT bir secret ver! Bos birakilirsa her baslatmada degisir
# ve tum oturumlar gecersiz olur.
JWT_SECRET = os.getenv("JWT_SECRET") or secrets.token_urlsafe(48)
JWT_ALG = "HS256"
JWT_TTL_HOURS = int(os.getenv("JWT_TTL_HOURS", "168"))  # 7 gun
BCRYPT_ROUNDS = int(os.getenv("BCRYPT_ROUNDS", "12"))

# Refresh cookie'nin Secure bayragi. HTTPS arkasinda (Caddy) true kalsin.
# Yalnizca yerel HTTP testi icin COOKIE_SECURE=false yapilabilir.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() == "true"

# G9 — Fail-fast: uretimde (COOKIE_SECURE=true) JWT_SECRET env'siz baslatma
# YASAK. Sessiz rastgele fallback her yeniden baslatmada tum oturumlari
# dusurur ve yanlis guven verir. Yerel test icin COOKIE_SECURE=false yeterli.
if COOKIE_SECURE and not os.getenv("JWT_SECRET"):
    raise RuntimeError(
        "JWT_SECRET tanimli degil! set_env.bat icinde sabit bir deger verin "
        "(olusturmak icin: python -c \"import secrets; print(secrets.token_urlsafe(48))\") "
        "veya yalniz yerel HTTP testi icin COOKIE_SECURE=false yapin."
    )

# Yeni kayitlara izin ver (False yaparsan kapali kayit).
ALLOW_REGISTRATION = os.getenv("ALLOW_REGISTRATION", "true").lower() == "true"

# --- Esyamanlilik ---
# Tek GPU: ayni anda 1 uretim. 3 kullanici icin yeterli.
MAX_CONCURRENT_GENERATIONS = int(os.getenv("MAX_CONCURRENT_GENERATIONS", "1"))

# --- Limitler ---
MAX_MESSAGE_CHARS = int(os.getenv("MAX_MESSAGE_CHARS", "32000"))
MAX_CHATS_PER_USER = int(os.getenv("MAX_CHATS_PER_USER", "200"))

# --- Otomatik kompaktlama (ozetleme) ---
# Pencereye sigmayan eski mesajlar modelle ozetlenip "surekli ozet" olarak tutulur.
ENABLE_COMPACTION = os.getenv("ENABLE_COMPACTION", "true").lower() == "true"
# Ozet icin pencerede ayrilan token payi.
SUMMARY_RESERVE = int(os.getenv("SUMMARY_RESERVE", "1500"))
# Ozetlenirken daima ham birakilacak en yeni mesaj sayisi.
COMPACT_KEEP_RECENT = int(os.getenv("COMPACT_KEEP_RECENT", "4"))

# --- Dosya yukleme / cikarma ---
# Yuklenen ham dosyalar kullanici klasorunde saklanir.
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "40"))
# Cikarilan metinden mesaja eklenecek azami karakter (pencereye sigsin diye).
MAX_FILE_TEXT_CHARS = int(os.getenv("MAX_FILE_TEXT_CHARS", "60000"))
# Dosya basina modele gonderilecek azami gorsel sayisi (16GB VRAM icin dusuk).
MAX_IMAGES_PER_FILE = int(os.getenv("MAX_IMAGES_PER_FILE", "10"))
# Gorsel uzun kenar azami piksel (kucultme).
IMAGE_MAX_EDGE = int(os.getenv("IMAGE_MAX_EDGE", "768"))
# Gomulu gorsellerde bu boyuttan kucukleri atla (logo/ikon eler). Slotlar
# gercek sekil/grafiklere gitsin. Dogrudan yuklenen gorsele uygulanmaz.
MIN_IMAGE_EDGE = int(os.getenv("MIN_IMAGE_EDGE", "96"))
# Vision modeli (Tepegöz/Korkut Ata) DOĞRUDAN görsel aldığında daha yüksek çözünürlük
# ve daha çok görsel gönderilir.
# Mistral Small 3.1: ~1024px kenar, istem başına 10 görsele kadar.
VISION_MAX_EDGE = int(os.getenv("VISION_MAX_EDGE", "1024"))
VISION_MAX_IMAGES = int(os.getenv("VISION_MAX_IMAGES", "10"))
# PDF sayfasini resme cevirirken DPI.
PDF_RENDER_DPI = int(os.getenv("PDF_RENDER_DPI", "150"))
# Sayfa "metinli" sayilmasi icin asgari karakter (altindaysa sayfa resme cevrilir).
PAGE_TEXT_THRESHOLD = int(os.getenv("PAGE_TEXT_THRESHOLD", "40"))
# Gorsel analizi tamamen kapatmak icin false yapin (sadece metin gonderilir).
# VRAM cokmesi yasarsaniz guvenli kacis yolu.
ENABLE_IMAGE_ANALYSIS = os.getenv("ENABLE_IMAGE_ANALYSIS", "true").lower() == "true"

# --- Gorsel betimleme (yalnizca RAG belge yukleme) ---
# Proje belgesindeki gorseller, AKTIF model gorsel yetenekliyse o modelle metne
# dokulur (model zaten bellekte -> ikinci model yuklenmez). Degilse atlanir.
# Gorsel basina betimleme metni azami karakter.
CAPTION_MAX_CHARS = int(os.getenv("CAPTION_MAX_CHARS", "4000"))

# --- Sistem promptlari (admin panelinden canli duzenlenebilir) ---
# Sunucunun modele kendiliginden ekledigi talimatlar. Bos birakilirsa varsayilana doner.
PROMPT_SUMMARY = os.getenv("PROMPT_SUMMARY",
    "Sen bir konusma ozetleyicisin. Verilen onceki ozet ve yeni mesajlari, "
    "ileride sohbete devam etmek icin gereken TUM onemli bilgileri (kararlar, "
    "olgular, isimler, tercihler, devam eden gorevler) koruyarak tek, kisa ve "
    "tutarli bir ozette birlestir. Ozeti konusmanin dilinde yaz. Sadece ozeti dondur.")
# Surekli ozetin modele verilirken basina eklenen baslik.
PROMPT_SUMMARY_PREFIX = os.getenv("PROMPT_SUMMARY_PREFIX", "Onceki konusmanin ozeti:")
# Proje belgesi (RAG) kesitlerinin basindaki talimat.
PROMPT_RAG = os.getenv("PROMPT_RAG",
    "Proje Belgeleri (ilgili kesimler). Yaniti bunlara dayandir ve "
    "kaynak numaralariyla ([1], [2]) atif yap:")
# Web arama sonuclarinin basindaki talimat. {query} arama sorgusuyla degistirilir.
PROMPT_WEB_SEARCH = os.getenv("PROMPT_WEB_SEARCH",
    "[WEB ARAMA SONUCLARI]\n"
    "Asagidaki guncel web kaynaklari '{query}' sorgusu icin getirildi. "
    "Yanitini bu kaynaklara dayandir, kaynak numaralariyla ([1], [2]) atif yap "
    "ve kaynaklarda olmayan bilgi uydurma.")
# RAG belgesindeki gorseli betimleme istemi (eski adi: CAPTION_PROMPT).
PROMPT_IMAGE_CAPTION = os.getenv("PROMPT_IMAGE_CAPTION", os.getenv("CAPTION_PROMPT",
    "Bu gorseli ayrintili ve tarafsiz acikla. Icindeki metin, tablo, grafik, "
    "sema, sekil ve onemli detaylari yaz. Yorum katma, sadece icerigi aktar."))

# --- Soruya bagli gorsel okuma (query-aware vision) KALDIRILDI ---
# Yeni kural: ana model gorsel yetenekliyse gorseller dogrudan ona gider;
# degilse gorseller tamamen yok sayilir (baska bir VL modelinden ozet uretilmez).

# --- Dusunme modu (Qwen3 vb. 'reasoning' modeller) ---
# Her zaman ACIK: model nihai cevaptan once <think>...</think> ile akil yurutur.
# Bu adimlar gizlenmez — ayri bir "thinking_delta" akisi olarak arayuze gonderilir
# ki kullanici dusunme surecini canli izleyebilsin (bkz. server/chat.py).
ENABLE_THINKING = os.getenv("ENABLE_THINKING", "true").lower() == "true"

# --- Tool Calling (Agentic) ---
# TOOLS_ENABLED + model destegi varsa: ana model native function-calling ile
# arac kullaniyor; dongu run_agent_turn icinde doner (loopback).
TOOLS_ENABLED = os.getenv("TOOLS_ENABLED", "true").lower() == "true"
# Maks. arac dongusu tur sayisi. Son turda araclarsiz kesin yanit verilir.
TOOLS_MAX_ITERS = int(os.getenv("TOOLS_MAX_ITERS", "4"))
TOOL_PYTHON_ENABLED = os.getenv("TOOL_PYTHON_ENABLED", "false").lower() == "true"
# Dongu icerisinde tam metin tutulacak en yeni arac sonucu sayisi; daha eski
# sonuclar kisaltilir (token optimizasyonu — baglama birikmesin).
TOOL_CONTEXT_KEEP_TURNS = int(os.getenv("TOOL_CONTEXT_KEEP_TURNS", "3"))
# Tek bir arac sonucunun baglama girecek azami karakteri (~4 karakter/token).
TOOL_RESULT_MAX_CHARS = int(os.getenv("TOOL_RESULT_MAX_CHARS", "6000"))

# --- Uzak Ollama proxy (api.rorcun.com/ollama) ---
# Caddy bu alt alan adini FastAPI'ye yonlendirir; FastAPI API key dogrulamasi
# yaptiktan sonra gercek Ollama endpoint'ine proxy yapar. Asla dogrudan Ollama
# disari acilmaz.
OLLAMA_PROXY_DOMAIN = os.getenv("OLLAMA_PROXY_DOMAIN", "api.rorcun.com")
OLLAMA_PROXY_PATH = os.getenv("OLLAMA_PROXY_PATH", "/ollama")
# Uzak baglantilar icin proxy uzerinden gitmeyi zorla. False ise baglantinin
# kendi base_url'i kullanilir (yalnizca guvenli ag/VPN senaryolarinda).
OLLAMA_PROXY_FORCE = os.getenv("OLLAMA_PROXY_FORCE", "true").lower() == "true"

# --- Aider / OpenAI uyumlu uclar (api.rorcun.com/v1) ---
# Aider gibi OpenAI-compatible istemciler https://api.rorcun.com/v1 uzerinden
# baglanir. /v1/models, /v1/chat/completions, /v1/completions ucları
# mevcut Ollama baglantilarini OpenAI formatinda sunar.
AIDER_DEFAULT_MODEL = os.getenv("AIDER_DEFAULT_MODEL", "qwen4:latest")
AIDER_REASONING_MODEL = os.getenv("AIDER_REASONING_MODEL", "qwen4:latest")

# --- MCP HTTP relay (mcp/ollama_mcp.py) — panel yonetimi ---
# Panel bu adresteki /healthz ve /mcp uclarini izler, sureci baslatir/durdurur.
# NOT: FastAPI ile relay AYNI makinede/container'da calisir, bu yuzden panel
# gosterimi ve ic saglik kontrolu her zaman MCP_HTTP_HOST (varsayilan 127.0.0.1)
# uzerinden yapilir — bu, relay'in DIS DINLEME adresinden (asagida
# MCP_BIND_HOST) bilerek ayri tutulur.
MCP_HTTP_HOST = os.getenv("MCP_HOST", "127.0.0.1")
MCP_HTTP_PORT = int(os.getenv("MCP_PORT", "8765"))
# Relay alt surecinin GERCEKTEN dinleyecegi adres. Windows'ta calistirmada
# 127.0.0.1 (varsayilan MCP_HTTP_HOST) yeterlidir; Docker'da ise container'in
# kendi loopback'i disaridan (host'taki Caddy dahil) erisilemez oldugu icin
# 0.0.0.0 gerekir (bkz. docker-compose.yml). Ayri tutulmasinin nedeni: panel
# gosterimi ve ic saglik kontrolu HER ZAMAN 127.0.0.1 kalsin (0.0.0.0'a
# baglanmak bazi ortamlarda beklenmedik davranabilir / kafa karistirir).
MCP_BIND_HOST = os.getenv("MCP_BIND_HOST", MCP_HTTP_HOST)
# Relay dosyalari: token (.mcp_token) mcp_http_baslat.bat ile AYNI dosyayi
# kullanir — iki yoldan baslansa da anahtar degismez.
MCP_DIR = BASE_DIR / "mcp"
MCP_TOKEN_FILE = MCP_DIR / ".mcp_token"
MCP_LOG_FILE = DATA_DIR / "mcp_server.log"

# --- RAG aday havuzu ---
# LLM rerank KALDIRILDI: her RAG sorgusunda kucuk model yuklemesi tek GPU'da
# ana modeli bosaltip yeniden yukletiyordu (cifte takas). Siralama artik tamamen
# yerel/bedava hibrit skor + MMR ile yapilir (bkz. rag_context._mmr).
# Bu deger yalnizca MMR'in secim yapacagi aday havuzu buyuklugudur.
RAG_RERANK_CANDIDATES = int(os.getenv("RAG_RERANK_CANDIDATES", "16"))

# --- Gorsel uretim (ComfyUI, Windows host'ta) ---
# Kimlik dogrulamasi YOK: yalniz loopback/Docker agi. Caddy'ye ASLA acma.
COMFY_HOST = os.getenv("COMFY_HOST", "http://127.0.0.1:8188")
# Prompt ureticisi: icerik politikasini (prompt_crafter) uygulayan standart model.
# Ollama'da yuklu olmali; yoksa zenginlestirme sessizce ham prompt'a duser.
IMAGE_PROMPT_MODEL = os.getenv("IMAGE_PROMPT_MODEL", "").strip() or SUMMARY_MODEL
IMAGES_DIR = DATA_DIR / "images"
IMAGE_GEN_ENABLED = os.getenv("IMAGE_GEN_ENABLED", "true").lower() == "true"
# Dis API (images_api): API anahtari basina ayni anda aktif (kuyrukta+calisan) is siniri.
IMAGE_API_MAX_ACTIVE = int(os.getenv("IMAGE_API_MAX_ACTIVE", "3"))
# Admin 'Modeller & Depolama' sayfasi: ComfyUI models klasorunun (salt-okunur) konteyner icindeki yolu.
# Bos/baglanmamissa sayfa yalniz ComfyUI'nin /models ad listesine duser (boyut yok).
COMFY_MODELS_DIR = os.getenv("COMFY_MODELS_DIR", "").strip()
# Gorseller YALNIZ data/images altinda tutulur: ComfyUI'nin kendi output klasorune
# yazdigi kopya, gorsel alindiktan sonra buradan silinir. Bos/erisilemez = silme yok
# (or. Docker'da ComfyUI ciktisi konteynerden gorunmuyorsa).
def _default_comfy_output() -> str:
    candidates = []
    if COMFY_MODELS_DIR:
        candidates.append(Path(COMFY_MODELS_DIR).parent / "output")
    candidates.append(Path(r"C:\AI\ComfyUI_windows_portable\ComfyUI\output"))
    for c in candidates:
        if c.is_dir():
            return str(c)
    return ""


COMFY_OUTPUT_DIR = os.getenv("COMFY_OUTPUT_DIR", "").strip() or _default_comfy_output()
# Duzenleme kaynaklari ComfyUI'nin input/localagent klasorune /upload/image ile yuklenir ve
# is bitince buradan silinir. Bos/erisilemez = silme yok (dosyalar overwrite ile birikmez).
COMFY_INPUT_DIR = os.getenv("COMFY_INPUT_DIR", "").strip() or (
    str(Path(COMFY_OUTPUT_DIR).parent / "input") if COMFY_OUTPUT_DIR
    and (Path(COMFY_OUTPUT_DIR).parent / "input").is_dir() else "")
# Duzenleme icin yuklenen kaynak gorseller: boyut/piksel siniri ve saklama suresi (saat).
IMAGE_UPLOAD_MAX_BYTES = int(os.getenv("IMAGE_UPLOAD_MAX_BYTES", str(20 * 1024 * 1024)))
IMAGE_UPLOAD_MAX_PIXELS = int(os.getenv("IMAGE_UPLOAD_MAX_PIXELS", str(25_000_000)))
IMAGE_UPLOAD_TTL_HOURS = int(os.getenv("IMAGE_UPLOAD_TTL_HOURS", "24"))
# ComfyUI baska makinedeyse (COMFY_HOST) urettigi/yuklenen kopyalari oradaki Strata ajanina
# sildir (/comfy/discard). Ajan token'i (STRATA_TOKEN_FILE) yoksa zaten atlanir.
COMFY_DISCARD_VIA_AGENT = os.getenv("COMFY_DISCARD_VIA_AGENT", "true").lower() == "true"


# --- Ana makine guc yonetimi (Wake-on-LAN + bosta kapatma; services/host_power.py) ---
# Ollama/Strata/ComfyUI ana makinede calisir. WOL_ENABLED=true iken LLM gerektiren bir istek
# geldiginde makine kapaliysa sihirli paket gonderilir ve Ollama yanit verene kadar beklenir.
# Makine WoL ile UYANDIRILDIYSA (zaten acik degilse), son istekten WOL_IDLE_SHUTDOWN_S sonra
# strata_agent'a kapatma istenir; ajan WOL_SHUTDOWN_DELAY_S geri sayar (makine kullaniliyorsa
# iptal edilebilir bildirim gosterir, kullanilmiyorsa sessizce kapatir).
WOL_ENABLED = os.getenv("WOL_ENABLED", "false").lower() == "true"
WOL_MAC = os.getenv("WOL_MAC", "").strip()
# Sihirli paketin gidecegi yayin adresleri (virgulle). Docker kopru aginda yayin LAN'a cikmaz;
# asil gonderimi host agindaki wol-relay servisi yapar (WOL_RELAY_DIR'deki istek dosyasi).
WOL_BROADCAST = [a.strip() for a in os.getenv("WOL_BROADCAST", "255.255.255.255").split(",") if a.strip()]
WOL_PORT = int(os.getenv("WOL_PORT", "9"))
WOL_RELAY_DIR = Path(os.getenv("WOL_RELAY_DIR", str(DATA_DIR / "wol")))
# Makinenin "ayakta" sayildigi adres (varsayilan: Ollama surumu).
WOL_CHECK_URL = os.getenv("WOL_CHECK_URL", "").strip() or f"{OLLAMA_HOST.rstrip('/')}/api/version"
WOL_WAKE_TIMEOUT_S = float(os.getenv("WOL_WAKE_TIMEOUT_S", "240"))
WOL_IDLE_SHUTDOWN_S = float(os.getenv("WOL_IDLE_SHUTDOWN_S", "1800"))
WOL_SHUTDOWN_DELAY_S = int(os.getenv("WOL_SHUTDOWN_DELAY_S", "180"))
