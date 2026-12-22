# Nerede ne değişir?

Bir şeyi değiştirmek için hangi dosyaya bakılacağını söyler. Aşağıdaki her satırda değişiklik
yalnız yazan yerde yapılır; menü, form, doğrulama ve API oradan beslenir.

## Arayüz

| Ne değişecek | Dosya |
|---|---|
| Sayfa eklemek, kaldırmak, taşımak; menü sırası, simge, gereken yetki | `web/src/app/navigation.tsx` → `PAGES` |
| Menü ve düğme metinleri | `web/src/i18n/locales/tr.json`, `en.json` (sayfalar: `nav.<id>`, `navDesc.<id>`) |
| Renkler, köşeler, yazı tipi, ortak sınıflar | `web/src/index.css` (değişkenler dosyanın başında) |
| Ortak parçalar: bölüm, satır, anahtar, sekme, menü, rozet, uyarı | `web/src/components/ui/kit.tsx` |
| Sol menü / sohbet listesi / projeler | `web/src/layouts/AppSidebar.tsx`, `components/chat/ChatHistory.tsx`, `components/chat/ProjectsPanel.tsx` |
| Mesaj yazma alanı | `web/src/components/chat/Composer.tsx` |
| Sohbetin sağ paneli | `web/src/components/chat/ToolsPanel.tsx` |
| Stüdyo formu / galeri / ayrıntı penceresi | `web/src/pages/studio/StudioForm.tsx`, `Gallery.tsx`, `JobDetail.tsx` |
| Ayar ve yönetim sayfaları | `web/src/pages/settings/`, `web/src/pages/admin/` |
| Etkinlik kaydındaki eylem adları ve süzgeç | `web/src/pages/admin/LogsPage.tsx` → `ACTIONS` |

Yeni bir ayar sayfası `Section` ve `Row` ile kurulur; başlığı ve açıklamayı yerleşim kendisi basar.

## Sunucu ayarları

`server/settings.py` → `SETTINGS`. Bir `Setting(...)` satırı eklemek yeter: varsayılanı
`server/config.py`'den okunur, doğrulama ve "Sunucu ayarları" sayfasındaki alan kendiliğinden gelir.
Seyrek kullanılan ayara `advanced=True` verilir; "Gelişmiş" altında görünür.

## Güvenlik filtreleri

Hepsi `server/safety/` altındadır; Stüdyo, API ve sohbet aracı aynı kodu çağırır.

| Ne değişecek | Dosya |
|---|---|
| Yetişkin içerik sözcükleri | `terms.py` |
| Yaş / çocuk koruması | `minors.py` |
| Anlam denetimi ve istem yazarına verilen talimat | `classifier.py` |
| Son karar: ne zaman engellenir | `policy.py` |
| Kim neyi kullanabilir, menüde ne görür | `permissions.py` (`features`) |

## Görsel ve video

| Ne değişecek | Dosya |
|---|---|
| Kipler (görsel, düzenle, video): kaynak sayısı, oranlar, süreler | `server/services/image_modes.py` → `MODES` |
| Görsel modelleri ve kalite kademeleri | `server/services/image_presets.py` |
| Video modeli | `server/services/video_presets.py` |
| İndirilecek model dosyaları | `scripts/comfy_models.json` |

Stüdyo formu seçenekleri `/api/v2/images/presets` yanıtından çizer; yeni bir oran ya da süre için
arayüzde değişiklik gerekmez.

## Sohbet modelleri

Modeller sayfasından yönetilir. Listenin katalog, Ollama ve Strata'dan nasıl birleştiği
`server/services/model_overview.py` içindedir.
