# Yerel Ollama MCP Sunucusu

Claude Desktop / Cowork / OpenCode içinden yerel modellere ve görsel üretime erişim.
Yalnızca 3 araç vardır: derin analiz (en büyük model), model listesi ve görsel üretimi.
(Genel sohbet, kod yazma, web arama ve uzak bağlantı araçları kaldırıldı: web arayüzü
ve OpenAI uyumlu API zaten bunları kendi başına yapar.)

## Araçlar

| Araç | Model/Kaynak | Ne için |
|------|--------------|---------|
| `derin_analiz` | `qwen4:latest` | Derin muhakeme, çok adımlı analiz (**yavaş** — dakikalar sürebilir). Uygulamanın API'sinden (GPU kuyruğu) geçer; `LOCALAGENT_API_KEY` gerekir. Model işi bitirince en geç `API_KEEP_ALIVE` (vars. 2 dk) sonra bellekten çıkar |
| `modelleri_listele` | — | Disk + bellek model durumu |
| `generate_image` | yerel ComfyUI (API üzerinden) | Görsel üretir; `LOCALAGENT_API_KEY` gerekir. Yol/URL metin olarak, `inline`/`both` ise önizleme görseli de döner; `save_dir` yalnızca `IMAGE_SAVE_ROOTS` içine yazar |

## Sağlık kontrolü (/healthz)

HTTP modunda token'sız `GET /healthz` ucu vardır:

```json
{ "status": "ok", "service": "yerel-ollama-mcp", "ollama": true, "tools": 3 }
```

`ollama` alanı Ollama'nın erişilebilir olduğunu gösterir. Panel
(Admin → MCP Server) bu ucu 10 saniyede bir yoklar.

## Kurulum

1. `derin_analiz` için `qwen4:latest` kurulu olsun (`ollama list` ile doğrulayın).
2. MCP SDK'yı projenin venv'ine kurun (`requirements.txt` artık `mcp[cli]`
   içerir; run.bat taze kurulumda otomatik kurar). Elle kurmak için:
   ```
   C:\Project\LocalAgentApi-WebU - OpenCode\.venv\Scripts\pip install "mcp[cli]"
   ```
3. Claude Desktop yapılandırmasına ekleyin —
   `%APPDATA%\Claude\claude_desktop_config.json` (yolları KENDİ proje
   klasörünüze göre düzeltin):
   ```json
   {
     "mcpServers": {
       "yerel-ollama": {
         "command": "C:\\Project\\LocalAgentApi-WebU - OpenCode\\.venv\\Scripts\\python.exe",
         "args": ["C:\\Project\\LocalAgentApi-WebU - OpenCode\\mcp\\ollama_mcp.py"],
         "env": {
           "OLLAMA_HOST": "http://127.0.0.1:11434",
           "MCP_REASONER_MODEL": "qwen4:latest",
           "LOCALAGENT_API_BASE": "http://127.0.0.1:9000",
           "LOCALAGENT_API_KEY": "loc_BURAYA_ANAHTAR"
         }
       }
     }
   }
   ```
   (Hazır kopya: `claude_desktop_config.example.json`)
4. Claude Desktop'ı yeniden başlatın. Araçlar 🔌 menüsünde görünür.

## Erişim modları

### Yerel (varsayılan — stdio)
Sunucu sürekli çalışmaz; Claude Desktop, config'deki komutu ihtiyaç anında
alt süreç olarak başlatır ve kapatır. Port/URL yoktur. Yukarıdaki kurulum
bunun içindir — başka bir şey çalıştırmanız gerekmez.

### Uzaktan (HTTP modu) — KURULU VE HAZIR

`mcp_http_baslat.bat` sunucuyu Streamable HTTP olarak açar ve **Caddy zaten
bu iş için hazırlanmış durumda** (bkz. proje kökündeki `Caddyfile`,
`handle /mcp /mcp/*` bloğu). VPN/Tailscale/port yönlendirme GEREKMEZ —
zaten açık olan 443 portu üzerinden, kimlik doğrulama (MCP_TOKEN) ile korunur:

```
Genel adres:  https://rorcun.com/mcp
Yerel adres:  http://127.0.0.1:8765/mcp   (yalnızca bu makineden)
```

`MCP_HOST` daima `127.0.0.1` kalır — port 8765 hiçbir zaman dışarı açılmaz;
dışarıdan tek erişim yolu Caddy'nin HTTPS ile sonlandırdığı `/mcp` yoludur.

### Kimlik doğrulama (MCP_TOKEN) — OTOMATİK

Kullanıcı kaydı/oturum sistemi gerekmez — tek sahipli servis için standart
çözüm statik API anahtarıdır. `mcp_http_baslat.bat` artık bunu **otomatik**
yapıyor: ilk çalıştırmada bir anahtar üretilip `mcp/.mcp_token` dosyasına
kaydedilir, sonraki her çalıştırmada aynı anahtar okunur (istemci config'i
bozulmaz) ve terminale genel adres + anahtar birlikte yazdırılır. Anahtarı
değiştirmek için `mcp/.mcp_token` dosyasını silip `.bat`'ı yeniden çalıştırmanız
yeterli — bu dosyayı paylaşmayın/versiyon kontrolüne eklemeyin.

`MCP_TOKEN` doluyken sunucu anahtarsız her isteği 401 ile reddeder.
127.0.0.1 dışına anahtarsız açılmaya çalışılırsa hiç başlamaz (fail-fast) —
bu ekstra bir güvenlik ağı, normal kullanımda tetiklenmez çünkü host zaten
127.0.0.1'de kalıyor.

İstemci tarafı — iki yol (ikisi de `.bat` çıktısında hazır yazılı gelir):

1. **Header destekleyen istemciler** (Claude Desktop remote URL):
   ```json
   { "mcpServers": { "yerel-ollama": {
       "url": "https://rorcun.com/mcp",
       "headers": { "Authorization": "Bearer BURAYA_TOKEN" } } } }
   ```
2. **Yalnız URL girilebilen istemciler** (claude.ai custom connector):
   token'ı URL'e query parametresi olarak ekleyin:
   ```
   https://rorcun.com/mcp?token=BURAYA_TOKEN
   ```

Notlar: Trafik uçtan uca Caddy'nin HTTPS'i içinde taşındığı için anahtar
düz metin olarak ağda dolaşmaz. Anahtar sızarsa `mcp/.mcp_token` dosyasını
silip sunucuyu yeniden başlatmanız yeterli — yeni anahtar üretilir.

## Panel yönetimi (Admin → MCP Server)

Artık `.bat`'a gerek yok — web panelinden yönetilir (yalnızca admin):

| Uç | İş |
|----|----|
| `GET /api/v2/mcp/status` | Çalışıyor/healthy/pid + maskeli token (10 sn'de bir otomatik yenilenir) |
| `POST /api/v2/mcp/start` | Relay'i alt süreç olarak başlatır; log `data/mcp_server.log`'a yazılır |
| `POST /api/v2/mcp/stop?force=true` | Durdurur. `force=true`: `.bat` ile başlatılmış dış örneği de düşürür |
| `GET /api/v2/mcp/token` | Tam anahtar (istemci config'i için) |
| `GET /api/v2/mcp/tools` | Sohbet-içi araçlar (REGISTRY) + relay'in CANLI tools/list çıktısı |

Panel ile başlatılan süreç "managed", `.bat` ile başlanan "external"
görünür; ikisi de aynı `mcp/.mcp_token` dosyasını kullandığı için istemci
config'i değişmez.

## Notlar

- **qwen4 hızı:** 16 GB VRAM'de 36 GB model kısmen CPU'da çalışır
  (~64 GB RAM önerilir). `derin_analiz` çağrıları dakikalar sürebilir; Claude
  aracı beklemeye devam eder. Hız isterseniz `MCP_REASONER_MODEL=gpt-oss:20b`.
- **OpenCode zaman aşımı:** OpenCode MCP araç çağrılarını varsayılan **60 sn** sonra keser.
  `derin_analiz` ve `generate_image` için OpenCode ayarında `"timeout": 1800000` (ms) verin.
- **GPU kuyruğu:** Web arayüzü, API ve MCP aynı GPU kapısından geçer: aynı büyük model
  birlikte çalışır, farklı büyük model ya da görsel işi geliş sırasıyla bekler. API/MCP isteği
  sırada en çok `GATE_QUEUE_TIMEOUT_S` (vars. 300 sn) bekler, sonra "Sırada bekleme süresi doldu"
  döner. Panelden başlatılan relay konteyner içinde çalışır; `derin_analiz` için `.env`'e
  `LOCALAGENT_API_KEY=loc_...` ekleyin.
- Modelleri değiştirmek için config'teki `env` bölümünü düzenleyip Claude
  Desktop'ı yeniden başlatmanız yeterli.
