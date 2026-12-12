import { isValidElement, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowLeft, Check, Copy, Moon, Sun, Zap } from 'lucide-react'
import { useAuthStore } from '../store/authStore'
import { useTheme } from '../hooks/useTheme'
import { toast } from '../components/ui/Feedback'

type SectionId = 'overview' | 'install' | 'first-model' | 'mcp-connect' | 'tool-writing' | 'rest-api' | 'cli'

const NAV_GROUPS: { title: string; items: { id: SectionId; label: string }[] }[] = [
  {
    title: 'Başlangıç',
    items: [
      { id: 'overview', label: 'Genel bakış' },
      { id: 'install', label: 'Kurulum' },
      { id: 'first-model', label: 'İlk model' },
    ],
  },
  {
    title: 'MCP',
    items: [
      { id: 'mcp-connect', label: 'Sunucuyu bağlama' },
      { id: 'tool-writing', label: 'Araç yazma' },
    ],
  },
  {
    title: 'Referans',
    items: [
      { id: 'rest-api', label: 'REST API' },
      { id: 'cli', label: 'CLI komutları' },
    ],
  },
]

function extractText(node: ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(extractText).join('')
  if (isValidElement<{ children?: ReactNode }>(node)) {
    const text = extractText(node.props.children)
    if (node.type === 'div') return `${text}\n`
    return text
  }
  return ''
}

function Code({ children }: { children: ReactNode }) {
  const [copied, setCopied] = useState(false)

  const copy = async () => {
    const raw = extractText(children).replace(/\n+$/, '').trim()
    try {
      await navigator.clipboard.writeText(raw)
      setCopied(true)
      toast('Kod panoya kopyalandı', 'success', 2000)
      setTimeout(() => setCopied(false), 1600)
    } catch {
      toast('Panoya kopyalanamadı', 'error')
    }
  }

  return (
    <div
      className="relative group rounded-[10px] p-4 pt-11 sm:pt-4 sm:pr-24 mb-5 text-[13.5px]"
      style={{
        background: 'var(--bg-subtle)',
        border: '1px solid var(--border)',
        fontFamily: 'var(--font-mono)',
        color: 'var(--text-2)',
        lineHeight: 1.9,
        whiteSpace: 'pre-wrap',
        overflowX: 'auto',
      }}
    >
      <button
        type="button"
        onClick={copy}
        title="Kopyala"
        aria-label="Kodu kopyala"
        className="pm-btn-ghost absolute top-2.5 right-2.5 px-2 py-1 text-[11px]"
        style={{
          background: 'var(--surface)',
          color: copied ? 'var(--success)' : 'var(--text-3)',
          fontFamily: 'var(--font-mono)',
        }}
      >
        {copied ? <Check size={13} /> : <Copy size={13} />}
        <span>{copied ? 'Kopyalandı' : 'Kopyala'}</span>
      </button>
      {children}
    </div>
  )
}

function Callout({ children }: { children: ReactNode }) {
  return (
    <div className="pm-card px-5 py-[18px] mb-6 flex gap-3.5 items-start">
      <Zap size={18} style={{ color: 'var(--accent)' }} className="shrink-0 mt-0.5" />
      <div className="text-sm" style={{ color: 'var(--text-2)' }}>
        {children}
      </div>
    </div>
  )
}

function H3({ children }: { children: ReactNode }) {
  return (
    <h3 className="text-[19px] font-semibold mt-7 mb-3" style={{ color: 'var(--text)' }}>
      {children}
    </h3>
  )
}

function P({ children }: { children: ReactNode }) {
  return (
    <p className="text-[15px] mb-5" style={{ color: 'var(--text-2)' }}>
      {children}
    </p>
  )
}

function Table({ head, rows }: { head: string[]; rows: (string | ReactNode)[][] }) {
  return (
    <div className="overflow-x-auto mb-5 rounded-[10px]" style={{ border: '1px solid var(--border)' }}>
      <table className="w-full text-[13.5px]" style={{ borderCollapse: 'collapse' }}>
        <thead>
          <tr style={{ background: 'var(--surface-2)' }}>
            {head.map((h) => (
              <th
                key={h}
                className="text-left px-3.5 py-2.5 font-semibold"
                style={{ color: 'var(--text-2)', borderBottom: '1px solid var(--border)' }}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} style={{ borderTop: i > 0 ? '1px solid var(--border-2)' : undefined, background: 'var(--surface)' }}>
              {r.map((c, j) => (
                <td
                  key={j}
                  className="px-3.5 py-2.5"
                  style={{
                    color: j === 0 ? 'var(--text)' : 'var(--text-2)',
                    fontFamily: j === 0 ? 'var(--font-mono)' : undefined,
                  }}
                >
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const CRUMBS: Record<SectionId, [string, string]> = {
  overview: ['Başlangıç', "LocalAgent'a genel bakış"],
  install: ['Başlangıç', 'Kurulum (Windows)'],
  'first-model': ['Başlangıç', 'İlk modelini indir'],
  'mcp-connect': ['MCP', 'MCP sunucusunu bağlama'],
  'tool-writing': ['MCP', 'Yeni bir araç yazma'],
  'rest-api': ['Referans', 'REST API'],
  cli: ['Referans', 'CLI / betik komutları'],
}

export default function DocsPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const token = useAuthStore((s) => s.accessToken)
  const { theme, setTheme } = useTheme()
  const isDark =
    theme === 'dark' ||
    (theme === 'system' && window.matchMedia?.('(prefers-color-scheme: dark)').matches)
  const [section, setSection] = useState<SectionId>('overview')
  const [crumbGroup, crumbTitle] = CRUMBS[section]

  return (
    <div className="min-h-[100dvh] overflow-x-hidden" style={{ background: 'var(--bg)' }}>
      <header
        className="flex items-center justify-between px-4 md:px-10 py-3.5 md:py-4"
        style={{ borderBottom: '1px solid var(--border-2)', background: 'var(--surface)' }}
      >
        <button
          type="button"
          onClick={() => navigate(token ? '/panel' : '/')}
          className="pm-btn-ghost px-3 py-1.5 text-sm"
        >
          <ArrowLeft size={15} /> {token ? 'Panele dön' : 'Ana sayfa'}
        </button>

        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <span className="logo-tile" style={{ width: 28, height: 28, fontSize: 12 }}>
              ›_
            </span>
            <span className="font-bold text-[15px]" style={{ color: 'var(--text)', letterSpacing: '-.02em' }}>
              {t('app.appName')}
            </span>
          </div>
          <button
            type="button"
            onClick={() => setTheme(isDark ? 'light' : 'dark')}
            title={isDark ? 'Açık tema' : 'Koyu tema'}
            aria-label="Tema değiştir"
            className="pm-btn-ghost w-[34px] h-[34px] p-0"
          >
            {isDark ? <Sun size={15} /> : <Moon size={15} />}
          </button>
        </div>
      </header>

      <div className="max-w-[1080px] mx-auto px-4 md:px-10 py-6 md:py-10">
        <div className="grid md:grid-cols-[220px_1fr] gap-8 items-start">
          <nav className="flex flex-col gap-0.5 text-[13.5px] md:sticky md:top-6">
            {NAV_GROUPS.map((g) => (
              <div key={g.title}>
                <div className="pm-kicker px-3 pt-3 pb-1.5">{g.title}</div>
                {g.items.map((it) => (
                  <button
                    key={it.id}
                    type="button"
                    onClick={() => setSection(it.id)}
                    className="block w-full text-left px-3 py-2 rounded-lg transition-colors"
                    style={{
                      border: 'none',
                      cursor: 'pointer',
                      color: section === it.id ? 'var(--accent)' : 'var(--text-2)',
                      background: section === it.id ? 'var(--accent-soft)' : 'transparent',
                      fontWeight: section === it.id ? 600 : 400,
                    }}
                  >
                    {it.label}
                  </button>
                ))}
              </div>
            ))}
          </nav>

          <article key={section} className="min-w-0 w-full max-w-[720px] anim-fade-up" style={{ lineHeight: 1.7 }}>
            <div className="pm-kicker mb-2" style={{ color: 'var(--accent)' }}>
              {crumbGroup}
            </div>
            <h2
              className="text-[30px] font-bold mb-4"
              style={{ color: 'var(--text)', letterSpacing: '-.02em' }}
            >
              {crumbTitle}
            </h2>

            {section === 'overview' && (
              <>
                <P>
                  {t('app.appName')}, Ollama üzerinde çalışan yerel dil modellerini kayıtlı kullanıcılara özel
                  sohbet geçmişiyle sunan, tek panelden yönetilen bir sistemdir. Ayrıca bir{' '}
                  <strong style={{ color: 'var(--text)' }}>MCP (Model Context Protocol)</strong> köprüsüyle bu
                  yerel modelleri Claude Desktop / claude.ai&apos;ye de açar. Veritabanı hariç her şey makinende kalır.
                </P>
                <Callout>
                  <strong style={{ color: 'var(--text)' }}>Hızlı başlangıç:</strong> Ollama&apos;yı çalıştır,{' '}
                  <code style={{ fontFamily: 'var(--font-mono)', color: 'var(--accent)' }}>call set_env.bat &amp;&amp; run.bat</code>{' '}
                  ile backend&apos;i başlat, panelden bir model indir. Hepsi bu — detaylar &quot;Kurulum&quot; sayfasında.
                </Callout>
                <H3>Temel kavramlar</H3>
                <ul className="pl-5 mb-5 text-[15px]" style={{ color: 'var(--text-2)' }}>
                  <li className="mb-2"><strong style={{ color: 'var(--text)' }}>Modeller</strong> — Ollama üzerinden çalışan yerel LLM&apos;ler. &quot;Modeller&quot; sekmesinden indirilir, belleğe alınır ve varsayılan sohbet modeli seçilir.</li>
                  <li className="mb-2"><strong style={{ color: 'var(--text)' }}>Sohbet içi araçlar</strong> — modelin çağırabileceği fonksiyonlar (hesap makinesi, Python, web arama); her sohbette otomatik etkin.</li>
                  <li className="mb-2"><strong style={{ color: 'var(--text)' }}>MCP relay</strong> — aynı yerel modelleri Claude Desktop/claude.ai&apos;ye açan ayrı bir köprü (bkz. &quot;MCP&quot; bölümü).</li>
                  <li className="mb-2"><strong style={{ color: 'var(--text)' }}>Kullanıcılar</strong> — davetli erişim; roller (admin/üye) &quot;Kullanıcılar&quot; sekmesinden yönetilir.</li>
                  <li className="mb-2"><strong style={{ color: 'var(--text)' }}>API Anahtarları</strong> — kişisel programatik erişim anahtarları oluşturulabilir; Aider ve MCP istemcilerinde kullanılabilir.</li>
                </ul>
                <P>
                  Devam etmek için soldan <strong style={{ color: 'var(--text)' }}>Kurulum</strong>&apos;u aç, ya da
                  doğrudan panele dön ve <strong style={{ color: 'var(--text)' }}>Sohbet</strong>&apos;e başla.
                </P>
              </>
            )}

            {section === 'install' && (
              <>
                <P>Tek makine, Windows üzerinde çalışacak şekilde tasarlandı. Veritabanı SQLite (dosya tabanlı) — ayrı bir DB sunucusu gerekmez.</P>
                <H3>1. Ön koşullar</H3>
                <ul className="pl-5 mb-5 text-[15px]" style={{ color: 'var(--text-2)' }}>
                  <li className="mb-2">Python 3.10+</li>
                  <li className="mb-2">Ollama kurulu ve çalışıyor (<code style={{ fontFamily: 'var(--font-mono)' }}>ollama serve</code>)</li>
                  <li className="mb-2">Node.js (web arayüzünü derlemek için — <code style={{ fontFamily: 'var(--font-mono)' }}>run.bat</code> otomatik yapar)</li>
                </ul>
                <H3>2. Ortam değişkenlerini ayarla</H3>
                <P>
                  <code style={{ fontFamily: 'var(--font-mono)' }}>set_env.example.bat</code> dosyasını{' '}
                  <code style={{ fontFamily: 'var(--font-mono)' }}>set_env.bat</code> olarak kopyala ve doldur.
                  En azından <code style={{ fontFamily: 'var(--font-mono)' }}>JWT_SECRET</code>&apos;i değiştir:
                </P>
                <Code>
                  <div><span style={{ color: 'var(--text-3)' }}># kalıcı, gizli bir anahtar üret</span></div>
                  <div><span style={{ color: 'var(--accent)' }}>$</span> python -c &quot;import secrets; print(secrets.token_urlsafe(48))&quot;</div>
                </Code>
                <H3>3. Başlat</H3>
                <Code>
                  <div><span style={{ color: 'var(--accent)' }}>$</span> call set_env.bat &amp;&amp; run.bat</div>
                </Code>
                <P>
                  İlk çalıştırmada sanal ortam (<code style={{ fontFamily: 'var(--font-mono)' }}>.venv</code>) kurulur,
                  bağımlılıklar (<code style={{ fontFamily: 'var(--font-mono)' }}>requirements.txt</code>) yüklenir ve
                  web arayüzü derlenir (<code style={{ fontFamily: 'var(--font-mono)' }}>web/dist</code> yoksa). Sunucu{' '}
                  <code style={{ fontFamily: 'var(--font-mono)' }}>http://127.0.0.1:9000</code> adresinde ayağa kalkar
                  (port <code style={{ fontFamily: 'var(--font-mono)' }}>set_env.bat</code>&apos;taki <code style={{ fontFamily: 'var(--font-mono)' }}>PORT</code> ile değişir).
                </P>
                <H3>4. İlk kullanıcıyı oluştur</H3>
                <P>Kayıt ekranından normal kayıt olunabilir; admin rolü gerekiyorsa (veya kayıt kapalıysa) doğrudan veritabanına ekle:</P>
                <Code>
                  <div><span style={{ color: 'var(--accent)' }}>$</span> .venv\Scripts\python.exe create_admin.py kullanici_adi GucluBirSifre123</div>
                </Code>
                <Callout>
                  3 kullanıcıyı ekledikten sonra <code style={{ fontFamily: 'var(--font-mono)' }}>set_env.bat</code>{' '}
                  içinde <code style={{ fontFamily: 'var(--font-mono)' }}>ALLOW_REGISTRATION=false</code> yaparak
                  açık kaydı kapat — internete açık bir kayıt ekranı bot hesaplara davetiyedir.
                </Callout>
                <H3>5. Dışarıdan erişim (opsiyonel)</H3>
                <P>
                  Sabit IP&apos;n varsa Caddy ile HTTPS: modemde yalnızca <strong style={{ color: 'var(--text)' }}>443</strong>{' '}
                  portunu bu makineye yönlendir (11434/Ollama asla açılmaz), sonra:
                </P>
                <Code>
                  <div><span style={{ color: 'var(--accent)' }}>$</span> caddy_baslat.bat</div>
                </Code>
              </>
            )}

            {section === 'first-model' && (
              <>
                <P>
                  Varsayılan model <code style={{ fontFamily: 'var(--font-mono)' }}>qwen3.6:35b-a3b-q4_K_M</code>{' '}
                  olarak ayarlıdır (<code style={{ fontFamily: 'var(--font-mono)' }}>set_env.bat</code> içindeki{' '}
                  <code style={{ fontFamily: 'var(--font-mono)' }}>MODEL_NAME</code>). Panelden farklı bir model
                  indirip varsayılan yapmak için:
                </P>
                <H3>Panelden indirme</H3>
                <ul className="pl-5 mb-5 text-[15px]" style={{ color: 'var(--text-2)' }}>
                  <li className="mb-2">Sol menüden <strong style={{ color: 'var(--text)' }}>Modeller</strong>&apos;e gir (admin rolü gerekir).</li>
                  <li className="mb-2">&quot;Sistem / Ollama&quot; kutusuna Ollama model adını yaz (örn. <code style={{ fontFamily: 'var(--font-mono)' }}>qwen2.5:7b-instruct</code>) ve İndir&apos;e bas — ilerleme canlı akar.</li>
                  <li className="mb-2">İndirilen model &quot;Katalog&quot;a manuel eklenip görünen ad/açıklama/hız puanı verilebilir; bu, sohbetteki model seçiciye yansır.</li>
                </ul>
                <H3>Komut satırından indirme</H3>
                <Code>
                  <div><span style={{ color: 'var(--accent)' }}>$</span> ollama pull qwen3-vl:8b   <span style={{ color: 'var(--text-3)' }}># hafif görü modeli: görsel sohbetler için seçilebilir</span></div>
                </Code>
                <H3>Hız ayarları (16GB VRAM için)</H3>
                <P>
                  Model bağlam penceresi <code style={{ fontFamily: 'var(--font-mono)' }}>NUM_CTX</code> (varsayılan{' '}
                  <code style={{ fontFamily: 'var(--font-mono)' }}>16384</code>) ile, GPU&apos;ya
                  yüklenecek katman sayısı <code style={{ fontFamily: 'var(--font-mono)' }}>NUM_GPU</code> ile
                  ayarlanır (<code style={{ fontFamily: 'var(--font-mono)' }}>set_env.bat</code>). Ollama&apos;nın kendi
                  hız ayarlarını (flash attention, KV cache) kalıcı yazmak için:
                </P>
                <Code>
                  <div><span style={{ color: 'var(--accent)' }}>$</span> ollama_hiz_ayarlari.bat</div>
                </Code>
              </>
            )}

            {section === 'mcp-connect' && (
              <>
                <P>
                  MCP relay (<code style={{ fontFamily: 'var(--font-mono)' }}>mcp/ollama_mcp.py</code>) yerel
                  modellerini Claude Desktop veya claude.ai&apos;ye araç olarak açar. İki erişim modu var.
                </P>
                <H3>Yerel (stdio) — Claude Desktop</H3>
                <ol className="pl-5 mb-5 text-[15px] list-decimal" style={{ color: 'var(--text-2)' }}>
                  <li className="mb-2">MCP SDK&apos;yı venv&apos;e kur: <code style={{ fontFamily: 'var(--font-mono)' }}>pip install &quot;mcp[cli]&quot;</code></li>
                  <li className="mb-2"><code style={{ fontFamily: 'var(--font-mono)' }}>%APPDATA%\Claude\claude_desktop_config.json</code>&apos;a ekle (hazır kopya: <code style={{ fontFamily: 'var(--font-mono)' }}>mcp/claude_desktop_config.example.json</code>):</li>
                </ol>
                <Code>{`{
  "mcpServers": {
    "yerel-ollama": {
      "command": ".venv\\\\Scripts\\\\python.exe",
      "args": ["mcp\\\\ollama_mcp.py"]
    }
  }
}`}</Code>
                <P>Claude Desktop&apos;ı yeniden başlat — araçlar menüsünde görünür. Port/URL yok; Claude betiği ihtiyaç anında kendisi başlatıp kapatır.</P>

                <H3>Uzaktan (HTTP modu) — hazır, VPN gerekmez</H3>
                <P>
                  <code style={{ fontFamily: 'var(--font-mono)' }}>mcp_http_baslat.bat</code> sunucuyu HTTP olarak
                  açar; proje Caddy&apos;si <code style={{ fontFamily: 'var(--font-mono)' }}>/mcp</code> yolunu zaten bu
                  sunucuya HTTPS ile proxy&apos;liyor. Token ilk çalıştırmada otomatik üretilip{' '}
                  <code style={{ fontFamily: 'var(--font-mono)' }}>mcp/.mcp_token</code> içine kaydedilir.
                </P>
                <Code>
                  <div><span style={{ color: 'var(--text-3)' }}># genel adres</span></div>
                  <div>https://agent.rorcun.com/mcp</div>
                </Code>
                <P>İstemci config&apos;i (header destekleyenler için):</P>
                <Code>{`{
  "mcpServers": {
    "yerel-ollama": {
      "url": "https://agent.rorcun.com/mcp",
      "headers": { "Authorization": "Bearer <mcp/.mcp_token icerigi>" }
    }
  }
}`}</Code>
                <P>Yalnız URL girilebilen istemciler (claude.ai custom connector) için token&apos;ı query string&apos;e ekle: <code style={{ fontFamily: 'var(--font-mono)' }}>https://agent.rorcun.com/mcp?token=...</code>. Detaylar için panelde <strong style={{ color: 'var(--text)' }}>MCP Server</strong> sayfasına bak.</P>
              </>
            )}

            {section === 'tool-writing' && (
              <>
                <P>İki ayrı araç sistemi var — birbirine karıştırmamak önemli:</P>
                <ul className="pl-5 mb-5 text-[15px]" style={{ color: 'var(--text-2)' }}>
                  <li className="mb-2"><strong style={{ color: 'var(--text)' }}>Sohbet içi araçlar</strong> (<code style={{ fontFamily: 'var(--font-mono)' }}>server/tools/</code>) — panel sohbetinde modelin otomatik çağırabildiği fonksiyonlar.</li>
                  <li className="mb-2"><strong style={{ color: 'var(--text)' }}>MCP relay araçları</strong> (<code style={{ fontFamily: 'var(--font-mono)' }}>mcp/ollama_mcp.py</code>) — Claude Desktop/claude.ai&apos;nin çağırdığı, ayrı bir süreçte çalışan araçlar.</li>
                </ul>

                <H3>Sohbet içi araç ekleme</H3>
                <P>
                  Yeni bir <code style={{ fontFamily: 'var(--font-mono)' }}>server/tools/xxx_tool.py</code> dosyası
                  yaz, bir <code style={{ fontFamily: 'var(--font-mono)' }}>ToolSpec</code> tanımlayıp{' '}
                  <code style={{ fontFamily: 'var(--font-mono)' }}>register_tool(...)</code> çağır, sonra{' '}
                  <code style={{ fontFamily: 'var(--font-mono)' }}>server/tools/__init__.py</code>&apos;daki import
                  listesine ekle. Gerçek örnek (<code style={{ fontFamily: 'var(--font-mono)' }}>calculator_tool.py</code>, kısaltılmış):
                </P>
                <Code>{`from . import ToolSpec, register_tool

async def _run(args: dict):
    expr = (args or {}).get("expression", "")
    # ... güvenli hesap ...
    return f"{expr} = {sonuc}"

register_tool(ToolSpec(
    name="calculator",
    description="Aritmetik/matematik ifadelerini kesin hesaplar.",
    parameters={
        "type": "object",
        "properties": {
            "expression": {"type": "string", "description": "orn '2*(3+4)**2'"}
        },
        "required": ["expression"],
    },
    run=_run,
))`}</Code>
                <P>
                  <code style={{ fontFamily: 'var(--font-mono)' }}>run(args)</code> ya düz bir metin döner (modele
                  gidecek sonuç), ya da <code style={{ fontFamily: 'var(--font-mono)' }}>{'{ "text": ..., "sources": [...] }'}</code>{' '}
                  (arayüzde kaynak göstermek için). Pipeline&apos;ı (<code style={{ fontFamily: 'var(--font-mono)' }}>run_agent_turn</code>) değiştirmene gerek yok.
                </P>

                <H3>MCP relay aracı ekleme</H3>
                <P>
                  <code style={{ fontFamily: 'var(--font-mono)' }}>mcp/ollama_mcp.py</code> içinde{' '}
                  <code style={{ fontFamily: 'var(--font-mono)' }}>@mcp.tool()</code> ile süslenmiş bir async
                  fonksiyon yaz — docstring&apos;i Claude&apos;un aracı ne zaman kullanacağına karar verdiği açıklamadır:
                </P>
                <Code>{`@mcp.tool()
async def yeni_arac(istem: str, baglam: str = "") -> str:
    """Kısa, net açıklama — Claude bunu okuyup ne zaman
    çağıracağına karar verir.

    Args:
        istem: Kullanıcının isteği.
        baglam: (opsiyonel) ek bağlam.
    """
    return await _chat(CHAT_MODEL, istem, system=baglam)`}</Code>
                <P>Claude Desktop&apos;ı yeniden başlatınca yeni araç menüsünde görünür; HTTP modunda da otomatik dahil olur.</P>
              </>
            )}

            {section === 'rest-api' && (
              <>
                <P>Tüm uçlar <code style={{ fontFamily: 'var(--font-mono)' }}>/api/v2</code> altında, JWT Bearer token ile korumalı (<code style={{ fontFamily: 'var(--font-mono)' }}>Authorization: Bearer ...</code>). Aşağıdaki gruplar gerçek router&apos;lardan alınmıştır.</P>

                <H3>auth</H3>
                <Table head={['Uç', 'Açıklama']} rows={[
                  ['POST /auth/register', 'Yeni kullanıcı kaydı (açıksa)'],
                  ['POST /auth/login', 'Giriş, access + refresh token döner'],
                  ['POST /auth/refresh', 'httpOnly cookie ile sessiz token yenileme'],
                  ['POST /auth/logout', 'Oturumu kapatır'],
                  ['GET /auth/me', 'Profil bilgisi'],
                  ['PATCH /auth/me/password', 'Şifre değiştir'],
                  ['PATCH /auth/me/preferences', 'Tema/dil/persona tercihleri'],
                ]} />

                <H3>chats</H3>
                <Table head={['Uç', 'Açıklama']} rows={[
                  ['GET/POST /chats', 'Listele / yeni sohbet oluştur'],
                  ['GET /chats/search', 'Sohbet içinde arama'],
                  ['GET/PATCH/DELETE /chats/{id}', 'Getir / yeniden adlandır-sabitle / sil'],
                  ['POST /chats/{id}/messages', 'Mesaj gönder (SSE stream yanıt)'],
                  ['POST /chats/{id}/regenerate', 'Son yanıtı yeniden üret'],
                  ['POST /chats/{id}/stop', 'Üretimi sunucu tarafında durdur'],
                  ['POST /chats/{id}/compact', 'Eski mesajları özetleyip sıkıştır'],
                  ['POST /chats/{id}/truncate', 'Bir mesajdan itibaren geçmişi kes'],
                  ['POST /chats/{id}/select-branch', 'Düzenlenmiş mesaj dallarından birini seç'],
                  ['POST/DELETE /chats/{id}/upload', 'Dosya ekle / eki kaldır'],
                  ['POST /chats/batch-summarize', 'Birden çok sohbeti özetle'],
                ]} />

                <H3>models</H3>
                <Table head={['Uç', 'Açıklama']} rows={[
                  ['GET /models', 'Kullanıcıya gösterilen model listesi'],
                  ['GET/POST /models/admin', 'Katalog listele / yeni model ekle (admin)'],
                  ['PATCH/DELETE /models/admin/{id}', 'Model düzenle / sil (admin)'],
                  ['GET /models/admin/status', 'Diskte + bellekte yüklü Ollama modelleri'],
                  ['POST /models/admin/pull', "Ollama'dan model indir (SSE ilerleme)"],
                  ['POST /models/admin/uninstall', 'Diskten model sil'],
                  ['POST /models/admin/retune', 'Otomatik moddaki modellerin num_ctx/num_gpu ayarlarını temizle'],
                ]} />

                <H3>admin</H3>
                <Table head={['Uç', 'Açıklama']} rows={[
                  ['GET /admin/users', 'Kullanıcı listesi'],
                  ['POST /admin/users', 'Yeni kullanıcı oluştur (admin)'],
                  ['PATCH /admin/users/{id}/role', 'Rol değiştir (admin/üye)'],
                  ['POST /admin/users/{id}/unlock', 'Brute-force kilidini aç'],
                  ['DELETE /admin/users/{id}/sessions', 'Kullanıcının oturumlarını kapat'],
                  ['DELETE /admin/users/{id}', 'Kullanıcıyı sil'],
                  ['GET /admin/stats', 'Genel istatistikler (Genel Bakış sayfası bunu kullanır)'],
                  ['GET /admin/audit', 'Audit log / olay kayıtları'],
                  ['GET/PUT /admin/settings', 'Sistem geneli ayarlar (NUM_CTX, ALLOW_REGISTRATION, ...)'],
                ]} />

                <H3>projects, rag, summaries</H3>
                <Table head={['Uç', 'Açıklama']} rows={[
                  ['GET/POST /projects', 'Proje çalışma alanları listele / oluştur'],
                  ['POST/DELETE /projects/{id}/chats/{chatId}', 'Sohbeti projeye ekle / çıkar'],
                  ['GET/POST/DELETE /projects/{id}/documents', 'Proje belgeleri'],
                  ['GET/POST /rag/documents', 'Bilgi tabanı belgeleri listele / yükle'],
                  ['POST /rag/query', 'Bilgi tabanında anlamsal arama'],
                  ['GET/DELETE /summaries', 'Sohbet özetlerini listele / sil'],
                ]} />
              </>
            )}

            {section === 'cli' && (
              <>
                <P>Ayrı bir &quot;localagent&quot; ikili dosyası yok — proje, Windows&apos;ta çift-tıkla veya terminalden çalıştırılan `.bat`/Python betikleriyle yönetiliyor.</P>
                <Table head={['Komut', 'Ne yapar']} rows={[
                  [<>run.bat</>, "Ana giriş noktası: venv kurar, bağımlılıkları yükler, web arayüzünü derler (gerekirse), FastAPI'yi başlatır."],
                  [<>start.bat</>, "run.bat'ı BUILD=1 ile çağırır — frontend'i her seferinde yeniden derler."],
                  [<>start_dev.bat</>, 'Geliştirme modu: FastAPI --reload + Vite dev server (5173) ayrı pencerelerde.'],
                  [<>caddy_baslat.bat</>, "Yalnızca Caddy'yi (HTTPS reverse proxy) başlatır; zaten çalışıyorsa ikinci kopya açmaz."],
                  [<>mcp_http_baslat.bat</>, "MCP relay'i HTTP modunda başlatır, token'ı otomatik üretir/okur."],
                  [<>ollama_hiz_ayarlari.bat</>, 'Ollama hız ortam değişkenlerini (flash attention, KV cache) kalıcı yazar.'],
                  [<>create_admin.py &lt;kullanici&gt; &lt;sifre&gt;</>, 'Veritabanına doğrudan admin kullanıcı ekler/günceller.'],
                  [<>create_tables.py</>, 'Veritabanı tablolarını (SQLAlchemy modelleri) sıfırdan oluşturur.'],
                ]} />
                <H3>Ortam değişkenleri (set_env.bat)</H3>
                <Table head={['Değişken', 'Varsayılan', 'Açıklama']} rows={[
                  ['JWT_SECRET', '—', 'Zorunlu, sabit gizli anahtar'],
                  ['PORT', '9000', 'Backend portu (Caddyfile ile aynı olmalı)'],
                  ['MODEL_NAME', 'qwen3.6:35b-a3b-q4_K_M', 'Varsayılan sohbet modeli'],
                  ['NUM_CTX', '16384', 'Modele giden bağlam penceresi'],
                  ['MAX_CHAT_TOKENS', '250000', 'Sohbet başına saklama sınırı'],
                  ['ALLOW_REGISTRATION', 'false', 'Yeni kayıt açık/kapalı'],
                ]} />
              </>
            )}
          </article>
        </div>
      </div>
    </div>
  )
}
