"""Canli ayar katmani.

Duzenlenebilir ayarlar data/settings.json'da tutulur ve calisirken `config`
modulune uygulanir (setattr). Boylece tum kod config.X'i okumaya devam eder,
degisiklikler yeniden baslatmadan etki eder.

YENI AYAR EKLEMEK: config.py'de varsayilanini tanimla, SETTINGS listesine bir satir ekle.
Panel formu bu listeden cizilir (GET /api/v2/admin/settings); arayuzde kod degismez.

PORT / JWT_SECRET / OLLAMA_HOST gibi degerler buraya DAHIL DEGIL (restart gerektirir).
"""
import json
import threading
from dataclasses import dataclass

from . import config

_LOCK = threading.Lock()
_FILE = config.DATA_DIR / "settings.json"

# Paneldeki bolumler (gosterim sirasiyla).
GROUPS: dict[str, str] = {
    "general": "Genel",
    "chat": "Sohbet",
    "files": "Dosya ve görsel",
    "gpu": "GPU",
    "prompts": "Sistem istemleri",
}


@dataclass(frozen=True)
class Setting:
    key: str                    # config modulundeki ad
    type: type                  # str | int | bool
    group: str                  # GROUPS anahtari
    label: str
    desc: str
    # Sayisal anahtarlar icin guvenli aralik: admin ucuk bir deger girince (orn.
    # NUM_CTX=10 milyon) Ollama runner'i OOM ile cokertmesin diye deger kirpilir.
    min: int | None = None
    max: int | None = None
    advanced: bool = False      # panelde "Gelişmiş" altinda gizli
    rows: int = 0               # >0: cok satirli metin kutusu
    blank_resets: bool = False  # bos birakilirsa varsayilana doner


SETTINGS: tuple[Setting, ...] = (
    # ── Genel ──
    Setting("ALLOW_REGISTRATION", bool, "general", "Yeni kayıt",
            "Giriş ekranından yeni hesap açılabilsin. Kullanıcılarını ekledikten sonra kapat."),
    Setting("MODEL_NAME", str, "general", "Varsayılan model",
            "Yeni sohbetlerin başladığı modelin ham adı. Modeller sayfasından da seçilebilir."),
    # ── Sohbet ──
    Setting("NUM_CTX", int, "chat", "Bağlam penceresi (token)",
            "Modele her istekte gönderilen en fazla token. Büyük değer daha çok hafıza ve daha çok VRAM "
            "demektir; 16 GB için 8192–32768 uygundur.", 1024, 131072),
    Setting("ENABLE_THINKING", bool, "chat", "Düşünme modu",
            "Model cevaptan önce düşünür. Zor sorularda daha iyi, genelde daha yavaş yanıt verir."),
    Setting("ENABLE_COMPACTION", bool, "chat", "Otomatik özetleme",
            "Pencereye sığmayan eski mesajlar özetlenir; uzun sohbetlerde geçmiş unutulmaz."),
    Setting("MAX_CHAT_TOKENS", int, "chat", "Sohbet saklama sınırı (token)",
            "Tek sohbette tutulacak en fazla token. Aşılınca yeni sohbet istenir.",
            10_000, 2_000_000, advanced=True),
    Setting("API_NUM_CTX", int, "chat", "API bağlam penceresi (token)",
            "/v1 istekleri (OpenCode, Aider, Cursor) için varsayılan. Öncelik: istekteki num_ctx, bağlantıya "
            "özel değer, bu ayar, model kataloğu. 0 = model kataloğu.", 0, 131072, advanced=True),
    # ── Dosya ve gorsel ──
    Setting("ENABLE_IMAGE_ANALYSIS", bool, "files", "Görsel analizi",
            "Ekli görseller, görsel destekleyen modele gönderilir. Kapalıyken hiç gönderilmez."),
    Setting("MAX_IMAGES_PER_FILE", int, "files", "Dosya başına görsel",
            "Bir dosyadan işlenecek en fazla görsel sayısı.", 1, 50),
    Setting("IMAGE_MAX_EDGE", int, "files", "Görsel uzun kenarı (px)",
            "Görseller bu boyuta küçültülür. Küçük değer az VRAM, az detay demektir.",
            128, 4096, advanced=True),
    Setting("MIN_IMAGE_EDGE", int, "files", "Asgari görsel boyutu (px)",
            "Bundan küçük gömülü görseller (logo, ikon) atlanır.", 0, 1024, advanced=True),
    Setting("MULTIMODAL_NUM_CTX", int, "files", "Görselli istek bağlamı (token)",
            "Görsel içeren isteklerde kullanılan daha küçük bağlam penceresi.",
            1024, 65536, advanced=True),
    # ── GPU ──
    Setting("NUM_GPU", int, "gpu", "GPU katman sayısı",
            "Modelin GPU'ya yüklenecek katmanları. Düşürmek VRAM açar ama yavaşlatır. 0 = otomatik.",
            0, 256, advanced=True),
    Setting("NUM_GPU_MULTIMODAL", int, "gpu", "Görselli istek GPU katmanı",
            "Görselli isteklere özel değer. Üsttekinden farklıysa model her geçişte yeniden yüklenir. "
            "0 = aynı.", 0, 256, advanced=True),
    # ── Sistem istemleri (sunucunun modele ekledigi talimatlar) ──
    Setting("PROMPT_SUMMARY", str, "prompts", "Özetleme",
            "Eski mesajlar özetlenirken modele verilen talimat.",
            advanced=True, rows=4, blank_resets=True),
    Setting("PROMPT_SUMMARY_PREFIX", str, "prompts", "Özet başlığı",
            "Özet sohbete eklenirken başına konan satır.",
            advanced=True, rows=1, blank_resets=True),
    Setting("PROMPT_RAG", str, "prompts", "Proje belgesi",
            "Bulunan belge kesitlerinin başına eklenen talimat.",
            advanced=True, rows=4, blank_resets=True),
    Setting("PROMPT_WEB_SEARCH", str, "prompts", "Web araması",
            "Arama sonuçlarının başına eklenen talimat. {query} arama sorgusuyla değiştirilir.",
            advanced=True, rows=4, blank_resets=True),
    Setting("PROMPT_IMAGE_CAPTION", str, "prompts", "Belge görseli betimleme",
            "Yüklenen belgedeki görseller bu istemle metne dökülür.",
            advanced=True, rows=4, blank_resets=True),
)

BY_KEY: dict[str, Setting] = {s.key: s for s in SETTINGS}

# settings.json uygulanmadan ONCEKI degerler (env/kod varsayilani) — panelde
# "varsayilana don" icin.
DEFAULTS: dict = {k: getattr(config, k) for k in BY_KEY}


def _coerce(s: Setting, v):
    if s.type is bool:
        if isinstance(v, bool):
            return v
        return str(v).strip().lower() in ("1", "true", "yes", "on", "evet")
    if s.type is int:
        iv = int(v)
        if s.min is not None:
            iv = max(s.min, iv)
        if s.max is not None:
            iv = min(s.max, iv)
        return iv
    text = str(v)
    if s.blank_resets and not text.strip():
        return DEFAULTS[s.key]
    return text


def _read_file() -> dict:
    try:
        with open(_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def init() -> None:
    """Baslangicta settings.json'u config'e uygula."""
    for k, v in _read_file().items():
        if k in BY_KEY:
            try:
                setattr(config, k, _coerce(BY_KEY[k], v))
            except (ValueError, TypeError):
                pass


def current() -> dict:
    """Su anki duzenlenebilir ayar degerleri."""
    return {k: getattr(config, k) for k in BY_KEY}


def schema() -> list[dict]:
    """Panel formu: gruplar ve icindeki ayarlar, guncel degerleriyle."""
    return [
        {"key": g, "label": label, "items": [
            {"key": s.key, "type": s.type.__name__, "label": s.label, "desc": s.desc,
             "min": s.min, "max": s.max, "advanced": s.advanced, "rows": s.rows,
             "value": getattr(config, s.key), "default": DEFAULTS[s.key]}
            for s in SETTINGS if s.group == g]}
        for g, label in GROUPS.items()
    ]


def update(changes: dict) -> dict:
    """Ayarlari canli uygula + settings.json'a yaz. Uygulanan degerleri dondurur."""
    applied = {}
    with _LOCK:
        data = _read_file()
        for k, v in changes.items():
            if k not in BY_KEY:
                continue
            try:
                val = _coerce(BY_KEY[k], v)
            except (ValueError, TypeError):
                continue
            setattr(config, k, val)
            data[k] = val
            applied[k] = val
        tmp = _FILE.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        tmp.replace(_FILE)
    return applied
