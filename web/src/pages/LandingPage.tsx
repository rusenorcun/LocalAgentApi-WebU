import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Sun, Moon, ArrowRight, Terminal, MessageSquare, Server, Sparkles } from 'lucide-react'
import { useTheme } from '../hooks/useTheme'

// Web sitesinin ana sayfası: Swiss-industrial / Post-Modern editoryal giriş ekranı.
export default function LandingPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { theme, setTheme } = useTheme()
  const isDark =
    theme === 'dark' ||
    (theme === 'system' && window.matchMedia?.('(prefers-color-scheme: dark)').matches)

  const capabilities = [
    {
      num: '01',
      icon: MessageSquare,
      title: 'Sohbet & Araçlar',
      desc: 'Yerel Ollama modellerinle akışkan sohbet, Python / hesap makinesi / web arama araçları ve proje belgeleri (RAG).',
    },
    {
      num: '02',
      icon: Server,
      title: 'MCP & API Köprüsü',
      desc: 'Claude Desktop, claude.ai, Aider ve OpenCode için tek noktadan HTTPS + Bearer token MCP relay ve /v1 uyumlu uç nokta.',
    },
    {
      num: '03',
      icon: Sparkles,
      title: 'Görsel & Çeviri',
      desc: 'Yerel ComfyUI ile görsel stüdyosu, akıllı prompt hazırlama, seed/LoRA kontrolü ve çok dilli yerel çeviri masası.',
    },
  ]

  return (
    <div
      className="relative min-h-[100dvh] flex flex-col overflow-x-hidden"
      style={{ background: 'var(--bg)' }}
    >
      {/* Statik mimari ızgara */}
      <div className="absolute inset-0 pointer-events-none arch-grid opacity-70" />

      {/* Header */}
      <header
        className="relative z-10 w-full max-w-[1200px] mx-auto flex items-center justify-between px-6 md:px-10 py-5"
        style={{ borderBottom: '1px solid var(--border-2)' }}
      >
        <div className="flex items-center gap-3 anim-fade-up">
          <span className="logo-tile" style={{ width: 34, height: 34, fontSize: 15 }}>
            ›_
          </span>
          <span
            className="font-bold text-[18px]"
            style={{ color: 'var(--text)', letterSpacing: '-.02em' }}
          >
            {t('app.appName')}
          </span>
          <span
            className="hidden sm:inline-flex items-center px-2 py-0.5 rounded text-[10px] font-semibold tracking-widest uppercase"
            style={{
              fontFamily: 'var(--font-mono)',
              background: 'var(--surface-2)',
              border: '1px solid var(--border)',
              color: 'var(--text-3)',
            }}
          >
            YEREL · ÖZEL
          </span>
        </div>

        <div className="flex items-center gap-2.5 anim-fade-up">
          <button
            type="button"
            onClick={() => setTheme(isDark ? 'light' : 'dark')}
            title={isDark ? 'Açık tema' : 'Koyu tema'}
            aria-label="Tema değiştir"
            className="pm-btn-ghost w-[38px] h-[38px] p-0"
          >
            {isDark ? <Sun size={16} /> : <Moon size={16} />}
          </button>
          <button
            type="button"
            onClick={() => navigate('/login')}
            className="pm-btn-ghost px-4 py-2 text-sm"
            style={{ background: 'var(--surface)' }}
          >
            {t('auth.login')}
          </button>
        </div>
      </header>

      {/* Hero */}
      <main className="relative z-10 flex-1 w-full max-w-[1200px] mx-auto px-6 md:px-10 py-10 md:py-16 flex flex-col gap-14">
        <div className="grid md:grid-cols-[1.1fr_0.9fr] gap-10 lg:gap-14 items-center">
          <div className="anim-fade-up">
            <h1
              className="font-bold mb-5 text-[36px] sm:text-[44px] md:text-[52px]"
              style={{ color: 'var(--text)', lineHeight: 1.08, letterSpacing: '-.03em' }}
            >
              Yerel LLM&apos;lerin ve
              <br />
              <span className="grad-text">MCP sunucun</span> için
              <br />
              tek kontrol paneli.
            </h1>

            <p
              className="text-[16px] md:text-[17px] mb-8 max-w-[460px]"
              style={{ color: 'var(--text-2)', lineHeight: 1.65 }}
            >
              Modelleri yönet, MCP araçlarını bağla, arkadaşlarınla paylaş ve her isteği izle —
              tümü kendi donanımında çalışırken.
            </p>

            <div className="flex flex-wrap gap-3 mb-10">
              <button
                type="button"
                onClick={() => navigate('/panel')}
                className="pm-btn-primary px-6 py-3 text-[15px]"
              >
                Panele gir <ArrowRight size={16} />
              </button>
              <button
                type="button"
                onClick={() => navigate('/docs')}
                className="pm-btn-ghost px-5 py-3 text-[15px]"
                style={{ background: 'var(--surface)' }}
              >
                Dokümantasyon
              </button>
            </div>

            <div
              className="grid grid-cols-3 gap-4 pt-6"
              style={{ borderTop: '1px solid var(--border)' }}
            >
              <Stat value="06" label="MCP & sohbet aracı" />
              <Stat value="16K" label="varsayılan bağlam" />
              <Stat value="100%" label="senin verinde" />
            </div>
          </div>

          {/* Basalt Terminal Card */}
          <div className="anim-fade-up">
            <div className="pm-card overflow-hidden" style={{ boxShadow: 'var(--shadow-xl)' }}>
              <div
                className="flex items-center justify-between px-4 py-3"
                style={{ borderBottom: '1px solid var(--border)', background: 'var(--surface-2)' }}
              >
                <div className="flex items-center gap-2">
                  <Terminal size={14} style={{ color: 'var(--accent)' }} />
                  <span
                    className="text-xs font-medium"
                    style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-2)' }}
                  >
                    127.0.0.1:9000
                  </span>
                </div>
                <span
                  className="text-[10.5px] px-2 py-0.5 rounded"
                  style={{
                    fontFamily: 'var(--font-mono)',
                    background: 'var(--surface)',
                    border: '1px solid var(--border)',
                    color: 'var(--success)',
                  }}
                >
                  ONLINE
                </span>
              </div>
              <div
                className="p-5 md:p-6 text-[13px]"
                style={{
                  fontFamily: 'var(--font-mono)',
                  lineHeight: 2,
                  background: 'var(--bg-subtle)',
                  color: 'var(--text-2)',
                }}
              >
                <div>
                  <span style={{ color: 'var(--accent)' }}>›</span> localagent serve --mcp --port 9000
                </div>
                <div>
                  <span style={{ color: 'var(--success)' }}>✓</span> fastapi çekirdeği dinlemede
                </div>
                <div>
                  <span style={{ color: 'var(--success)' }}>✓</span> ollama modeli belleğe hazır
                </div>
                <div>
                  <span style={{ color: 'var(--info)' }}>→</span> kayıtlı araçlar: web_search, python, rag
                </div>
                <div>
                  <span style={{ color: 'var(--info)' }}>→</span> mcp relay: https://agent.rorcun.com/mcp
                </div>
                <div>
                  <span style={{ color: 'var(--accent)' }}>›</span> hazır
                  <span
                    className="inline-block w-[8px] h-4 ml-1.5 align-[-3px]"
                    style={{ background: 'var(--accent)', animation: 'blink 1s step-end infinite' }}
                  />
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* 3-Column Bento Capability Strip */}
        <section aria-label="Yetenekler" className="grid md:grid-cols-3 gap-4 anim-fade-up">
          {capabilities.map((cap) => (
            <div key={cap.num} className="pm-card p-5 flex flex-col gap-3">
              <div className="flex items-center justify-between">
                <cap.icon size={18} style={{ color: 'var(--accent)' }} />
              </div>
              <h2
                className="text-[17px] font-semibold m-0"
                style={{ color: 'var(--text)', letterSpacing: '-.01em' }}
              >
                {cap.title}
              </h2>
              <p className="text-[13.5px] m-0 leading-relaxed" style={{ color: 'var(--text-2)' }}>
                {cap.desc}
              </p>
            </div>
          ))}
        </section>
      </main>

      <footer
        className="relative z-10 w-full max-w-[1200px] mx-auto px-6 md:px-10 py-5 flex flex-wrap items-center justify-between gap-2 text-[12.5px]"
        style={{ color: 'var(--text-3)', borderTop: '1px solid var(--border-2)' }}
      >
        <span>{t('app.appName')} · yalnızca davetli erişim</span>
        <span style={{ fontFamily: 'var(--font-mono)' }}>LOCAL · PRIVATE · SELF-HOSTED</span>
      </footer>
    </div>
  )
}

function Stat({ value, label }: { value: string; label: string }) {
  return (
    <div>
      <div
        className="font-bold text-2xl tabular-nums"
        style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
      >
        {value}
      </div>
      <div className="text-[12.5px] mt-0.5" style={{ color: 'var(--text-3)' }}>
        {label}
      </div>
    </div>
  )
}
