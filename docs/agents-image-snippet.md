# Ajan talimatı: yerel görsel üretimi

Aşağıdaki bloğu projenin `AGENTS.md` / `CLAUDE.md` dosyasına ekleyin (Claude Code, Aider, OpenCode…).

---

## Görsel üretimi

Bir görsel (illüstrasyon, ikon, arka plan, poster) gerektiğinde yerel üretici kullan:

    localagent-img "<görselin tarifi>" --aspect 16:9 --out ./images

- Komut dosya yolunu stdout'a yazar (örn. `./images/yagmurlu-sokak-7.png`); kodda/Markdown'da bu yolu kullan.
- `--preset auto` varsayılandır; yalnızca kullanıcı belirli bir model isterse değiştir.
- Çıkış kodu 0 değilse stderr'deki mesajı kullanıcıya göster; 4 = iş hâlâ sürüyor (id'yi bildir).
- Ortam: `LOCALAGENT_API_KEY` (zorunlu), `LOCALAGENT_API_BASE` (örn. `https://api.rorcun.com`).
- Aynı istem + seed dosyanın üzerine yazmaz (`-2`, `-3` eklenir).

MCP üzerinden bağlıysan aynı iş `generate_image` aracıyla yapılır (`save_dir` yalnızca sunucunun izin verdiği klasörlere yazar).
