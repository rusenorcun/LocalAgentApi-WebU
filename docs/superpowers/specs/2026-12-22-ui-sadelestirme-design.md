# Arayüz sadeleştirme — tasarım ve plan

Tarih: 2026-12-22 · Durum: uygulanıyor

## Sorun

Özellikler üst üste eklendikçe aynı bilgi birden fazla yere yazıldı ve gösterildi:

| Belirti | Neden |
|---|---|
| Sol tarafta iki ayrı sütun, 13 menü maddesi | Her özellik kendi sayfasını menüye ekledi |
| "Genel Bakış" sayfası | Sohbet, proje, yer imi, model ve sistem ekranlarının kopyası |
| Aynı model tek sayfada 4 kez | Çalışan / diskte / hız testi / katalog ayrı tablolar |
| Yeni sayfa eklemek 4 dosya değiştiriyor | Rota, menü, komut paleti ve başlık ayrı listeler |
| Yeni sunucu ayarı 2 dosya değiştiriyor | Tür ve sınır backend'de, etiket ve grup frontend'de |
| Stüdyo'da kip başına ayrı istem ve kaynak listesi | `/presets` düz `edit_*` / `video_*` alanları döndürüyor |
| Yetki kontrolü her sayfada yeniden yazılı | Backend ham bayrak döndürüyor, kural frontend'de |

## İlkeler

1. Bir bilgi tek yerde tanımlanır, gerisi ondan üretilir.
2. Bir ekranda ilk bakışta yalnızca sık kullanılan seçenekler görünür; kalanı "Gelişmiş" altındadır. Hiçbir özellik silinmez.
3. Eski adresler yönlendirilir, yer imleri kırılmaz.
4. İçerik filtrelerinin (`server/safety/`) davranışı değişmez.

## Tasarım

### 1. Gezinme

Tek sol çubuk: **Sohbet · Stüdyo · Çeviri**, altında sohbet geçmişi, en altta hesap menüsü
(ayarlar, tema, kısayollar, dokümantasyon, çıkış). `/settings` altında aynı çubuk ayar
bölümlerini gösterir. Telefonda aynı çubuk tek bir çekmecedir.

| Grup | Bölümler |
|---|---|
| Kişisel | Genel, Kişilik, Hesap |
| Bağlantılar | API anahtarları, MCP |
| Yönetim (yalnızca yönetici) | Modeller, Kullanıcılar, Sunucu, Sistem, Kayıtlar |

`web/src/app/navigation.tsx` tek kayıttır: kimlik, yol, etiket, ikon, grup, gereken yetki,
sayfa bileşeni ve eski adresler. Çubuk, komut paleti, başlıklar, rotalar ve yönlendirmeler
buradan üretilir.

"Genel Bakış" kalkar (`/panel` → `/chat`); tek özgün içeriği olan yönetici sayıları
Sistem sayfasına taşınır.

### 2. Sohbet

- Giriş alanı her ekranda tek düzen: `＋` menüsü (dosya, web araması, ses), model seçici,
  bağlam halkası, gönder.
- Bağlam uzunluğu yalnızca sohbet ayarlarındadır; halka durumu gösterir ve özetler.
- İki boşluk sürgüsü yerine "İçerik genişliği: Dar / Normal / Geniş".

### 3. Stüdyo

Bütün kipler tek istem ve tek kaynak listesi kullanır. Görünenler: istem, kaynak, kalite,
oran (videoda süre). Kalanlar "Gelişmiş" altında. Form, ayrıntı ve galeri ayrı dosyalardır.

### 4. Modeller

Üç sekme: **Sohbet** (her model tek satır), **Görsel**, **Disk**.

### 5. Backend

- **Ayar şeması** (`server/settings.py`): her ayar tek `Setting` kaydıdır (anahtar, tür, grup,
  etiket, açıklama, sınır, varsayılan, gelişmiş mi). `GET /api/v2/admin/settings` şemayı
  gruplarıyla döndürür; arayüz formu ondan çizer.
- **Yetenekler**: `GET /auth/me` ek olarak `features` döndürür (`images`, `nsfw`, `admin`).
  `can_*` alanları kalır.
- **Görsel kipleri** (`server/services/image_modes.py`): kip başına etiket, kaynak sınırı,
  kaliteler ve süreler. `/presets` yanıtında `modes: [...]`; düz `edit_*` / `video_*`
  alanlarının yerini alır.
- **Model özeti**: `GET /api/v2/models/admin` katalog, disk ve bellek bilgisini model başına tek
  satırda birleştirir (`server/services/model_overview.py`); ayrı `/admin/status` ucu kalkar.

## Uygulama sırası

1. Backend: ayar şeması, yetenekler, görsel kipleri, model özeti (testleriyle).
2. Frontend temeli: ortak arayüz parçaları, gezinme kaydı, tek çubuk, yönlendirmeler.
3. Ayarlar ve Modeller sayfaları.
4. Stüdyo, giriş alanı, sohbet ayarları.
5. Kullanılmayan kodun temizliği, dil dosyaları, `docs/NEREDE-NE-DEGISIR.md`.
6. Testler, derleme, tarayıcıda doğrulama.

## Kapsam dışı

Filtre kuralları, veritabanı şeması, sohbet/ajan mantığı, karşılama ve giriş sayfalarının tasarımı.
