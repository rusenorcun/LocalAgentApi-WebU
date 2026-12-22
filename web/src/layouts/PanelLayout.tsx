import { useEffect, useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import {
  LayoutGrid, MessageSquare, Cpu, Server, KeyRound, ScrollText, Users, FileText, Settings, LogOut,
  Menu, X, Activity, Image as ImageIcon, HardDrive, Languages, Sun, Moon, Search, PanelLeftClose, PanelLeftOpen, Keyboard,
} from 'lucide-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useAuthStore } from '../store/authStore'
import { useUIStore } from '../store/uiStore'
import { useTheme } from '../hooks/useTheme'
import { logout as apiLogout, getMe } from '../api/auth'
import { createChat } from '../api/chats'
import { lockBodyScroll } from '../lib/scrollLock'
import CommandPalette from '../components/chat/CommandPalette'
import ShortcutsModal from '../components/ui/ShortcutsModal'

type NavSection = 'workspace' | 'connect' | 'admin'

interface NavItem {
  id: string
  section: NavSection
  labelKey: string
  fallbackLabel: string
  icon: typeof LayoutGrid
  path: string
  match: (p: string) => boolean
  adminOnly?: boolean
  imageOnly?: boolean
}

const NAV_ITEMS: NavItem[] = [
  { id: 'dashboard', section: 'workspace', labelKey: 'nav.overview', fallbackLabel: 'Genel Bakış', icon: LayoutGrid, path: '/panel', match: (p) => p === '/panel' },
  { id: 'chat', section: 'workspace', labelKey: 'nav.chat', fallbackLabel: 'Sohbet', icon: MessageSquare, path: '/chat', match: (p) => p.startsWith('/chat') },
  { id: 'studio', section: 'workspace', labelKey: 'nav.studio', fallbackLabel: 'Stüdyo', icon: ImageIcon, path: '/studio', match: (p) => p.startsWith('/studio'), imageOnly: true },
  { id: 'translate', section: 'workspace', labelKey: 'nav.translate', fallbackLabel: 'Çeviri', icon: Languages, path: '/translate', match: (p) => p.startsWith('/translate') },
  { id: 'settings', section: 'workspace', labelKey: 'nav.settings', fallbackLabel: 'Ayarlar', icon: Settings, path: '/settings/persona', match: (p) => p.startsWith('/settings') || p.startsWith('/admin/settings') },

  { id: 'mcp', section: 'connect', labelKey: 'nav.mcp', fallbackLabel: 'MCP Server', icon: Server, path: '/mcp', match: (p) => p === '/mcp' },
  { id: 'apikeys', section: 'connect', labelKey: 'nav.apikeys', fallbackLabel: 'API Bağlantıları', icon: KeyRound, path: '/apikeys', match: (p) => p === '/apikeys' },
  { id: 'docs', section: 'connect', labelKey: 'nav.docs', fallbackLabel: 'Dokümantasyon', icon: FileText, path: '/docs', match: (p) => p.startsWith('/docs') },

  { id: 'system', section: 'admin', labelKey: 'nav.system', fallbackLabel: 'Sistem Monitörü', icon: Activity, path: '/system', match: (p) => p.startsWith('/system'), adminOnly: true },
  { id: 'models', section: 'admin', labelKey: 'nav.models', fallbackLabel: 'Modeller', icon: Cpu, path: '/admin/models', match: (p) => p.startsWith('/admin/models'), adminOnly: true },
  { id: 'storage', section: 'admin', labelKey: 'nav.storage', fallbackLabel: 'Modeller & Depolama', icon: HardDrive, path: '/models', match: (p) => p === '/models', adminOnly: true },
  { id: 'logs', section: 'admin', labelKey: 'nav.logs', fallbackLabel: 'Loglar', icon: ScrollText, path: '/admin/audit', match: (p) => p.startsWith('/admin/audit'), adminOnly: true },
  { id: 'users', section: 'admin', labelKey: 'nav.users', fallbackLabel: 'Kullanıcılar', icon: Users, path: '/admin/users', match: (p) => p.startsWith('/admin/users'), adminOnly: true },
]

const SECTION_META: { id: NavSection; labelKey: string; fallback: string }[] = [
  { id: 'workspace', labelKey: 'nav.groupWorkspace', fallback: 'ÇALIŞMA ALANI' },
  { id: 'connect', labelKey: 'nav.groupConnect', fallback: 'BAĞLANTI & API' },
  { id: 'admin', labelKey: 'nav.groupAdmin', fallback: 'YÖNETİM' },
]

const TITLES: Record<string, [string, string]> = {
  dashboard: ['Genel Bakış', 'Sisteminin anlık durumu'],
  system: ['Sistem Monitörü', 'Sistem durumunu ve kaynakları izle'],
  chat: ['Sohbet', 'Yerel modelinle konuş — MCP araçları etkin'],
  models: ['Modeller', "Yerel LLM'lerini indir, yükle ve yönet"],
  storage: ['Modeller & Depolama', 'İndirilmiş modeller, disk kullanımı ve preset durumu'],
  mcp: ['MCP Server', 'Model Context Protocol sunucusu kurulumu ve araçlar'],
  studio: ['Görsel Stüdyosu', 'Yerel görsel ve video üretimi'],
  translate: ['Çeviri', 'Yerel modelle Türkçe, İngilizce ve diğer diller arası çeviri'],
  apikeys: ['API Bağlantıları', 'Ollama endpoint bağlantıları ve kişisel API anahtarları'],
  logs: ['Loglar', 'Sistem ve yönetim olayları'],
  users: ['Kullanıcılar', 'Erişimi olan kişileri yönet'],
  docs: ['Dokümantasyon', "LocalAgent nasıl kurulur ve kullanılır"],
  settings: ['Ayarlar', 'Sistem ve tercih ayarları'],
}

export default function PanelLayout() {
  const { t } = useTranslation()
  const loc = useLocation()
  const navigate = useNavigate()
  const { username, role, logout } = useAuthStore()
  const { theme, setTheme } = useTheme()
  const [menuOpen, setMenuOpen] = useState(false)
  // Paylaşılan store'da: sohbet rotasındayken ChatPage'in kendi üst çubuğu da
  // bu çekmeceyi açabilsin diye (bkz. ChatPage.tsx).
  const mobileNavOpen = useUIStore((s) => s.mainNavOpen)
  const setMobileNavOpen = useUIStore((s) => s.setMainNavOpen)
  const navCollapsed = useUIStore((s) => s.navCollapsed)
  const toggleNavCollapsed = useUIStore((s) => s.toggleNavCollapsed)
  const setCommandPaletteOpen = useUIStore((s) => s.setCommandPaletteOpen)
  const setShortcutsOpen = useUIStore((s) => s.setShortcutsOpen)
  const activeProjectId = useUIStore((s) => s.activeProjectId)
  const qc = useQueryClient()
  const chatGapPercent = useUIStore((s) => s.chatGapPercent ?? 8)
  const isDark = theme === 'dark' || (theme === 'system' && window.matchMedia?.('(prefers-color-scheme: dark)').matches)

  // Global kısayollar: Alt+N (yeni sohbet), Ctrl+Shift+L (tema), Shift+? (kısayol yardımı)
  useEffect(() => {
    const onGlobalKey = (e: KeyboardEvent) => {
      if (e.altKey && !e.ctrlKey && !e.metaKey && e.key.toLowerCase() === 'n') {
        e.preventDefault()
        createChat(t('chat.newChat', 'Yeni sohbet'), undefined, activeProjectId || undefined)
          .then((r) => {
            qc.invalidateQueries({ queryKey: ['chats'] })
            navigate(`/chat/${r.data.id}`)
          })
          .catch(() => navigate('/chat'))
        return
      }
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'l') {
        e.preventDefault()
        setTheme(isDark ? 'light' : 'dark')
        return
      }
      if (e.key === '?' && e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey) {
        const el = document.activeElement as HTMLElement | null
        const tag = el?.tagName
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el?.isContentEditable) return
        e.preventDefault()
        setShortcutsOpen(!useUIStore.getState().shortcutsOpen)
      }
    }
    window.addEventListener('keydown', onGlobalKey)
    return () => window.removeEventListener('keydown', onGlobalKey)
  }, [isDark, setTheme, setShortcutsOpen, navigate, qc, activeProjectId, t])

  // Rota değişince mobilde açık kalan gezinme çekmecesini otomatik kapat.
  useEffect(() => { setMobileNavOpen(false) }, [loc.pathname]) // eslint-disable-line react-hooks/exhaustive-deps

  // Çekmece açıkken: arka plan kaymasın + Esc ile kapansın.
  useEffect(() => {
    if (!mobileNavOpen) return
    const release = lockBodyScroll()
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setMobileNavOpen(false) }
    window.addEventListener('keydown', onKey)
    return () => {
      release()
      window.removeEventListener('keydown', onKey)
    }
  }, [mobileNavOpen, setMobileNavOpen])

  const { data: me } = useQuery({ queryKey: ['me'], queryFn: () => getMe().then((r) => r.data), staleTime: 60_000 })
  const visibleItems = NAV_ITEMS.filter((it) =>
    (!it.adminOnly || role === 'admin') &&
    (!it.imageOnly || role === 'admin' || Boolean(me?.can_generate_images)))
  const active = NAV_ITEMS.find((it) => it.match(loc.pathname))
  const [fallbackTitle, pageSubtitle] = (active && TITLES[active.id]) || ['', '']
  const pageTitle = active ? t(active.labelKey, fallbackTitle) : ''

  // Sohbet kendi tam ekran düzenini (mesajlar + composer) yönetir; header/main padding'i olmadan tam yer kaplasın.
  const isChatRoute = loc.pathname.startsWith('/chat')

  const handleLogout = async () => {
    await apiLogout().catch(() => {})
    logout()
    navigate('/login')
  }

  return (
    <div
      className={`grid grid-cols-1 ${!isChatRoute ? 'grid-rows-[auto_1fr] md:grid-rows-none' : ''} ${navCollapsed ? 'md:grid-cols-[64px_1fr]' : 'md:grid-cols-[232px_1fr]'} min-h-[100dvh]`}
      style={{ background: 'var(--bg)' }}
    >
      {/* Mobil üst çubuk: yalnızca sohbet DIŞI rotalarda */}
      {!isChatRoute && (
        <div
          className="md:hidden flex items-center justify-between px-4 py-3 sticky top-0 z-30 pt-safe"
          style={{
            borderBottom: '1px solid var(--border-2)',
            background: 'color-mix(in srgb, var(--surface) 88%, transparent)',
            backdropFilter: 'blur(10px)',
          }}
        >
          <button
            onClick={() => setMobileNavOpen(true)}
            className="p-2 -ml-2 rounded-lg"
            style={{ background: 'none', border: 'none', color: 'var(--text)', cursor: 'pointer' }}
          >
            <Menu size={20} />
          </button>
          <div className="flex items-center gap-2">
            <span className="logo-tile" style={{ width: 26, height: 26, fontSize: 11 }}>›_</span>
            <span className="font-bold text-[14px]" style={{ color: 'var(--text)', letterSpacing: '-.02em' }}>
              {t('app.appName')}
            </span>
          </div>
          <div className="flex items-center gap-1 -mr-2">
            <button
              onClick={() => setCommandPaletteOpen(true)}
              title={t('nav.commandsShortcut', 'Komutlar')}
              className="p-2 rounded-lg"
              style={{ background: 'none', border: 'none', color: 'var(--text-2)', cursor: 'pointer' }}
            >
              <Search size={17} />
            </button>
            <button
              onClick={() => setTheme(isDark ? 'light' : 'dark')}
              className="p-2 rounded-lg"
              style={{ background: 'none', border: 'none', color: 'var(--text-2)', cursor: 'pointer' }}
            >
              {isDark ? <Sun size={17} /> : <Moon size={17} />}
            </button>
          </div>
        </div>
      )}

      {/* Mobilde çekmece açıkken arkaya karartma */}
      {mobileNavOpen && (
        <div className="drawer-scrim is-nav md:hidden" onClick={() => setMobileNavOpen(false)} />
      )}

      {/* SIDEBAR — md+ ekranlarda sabit sütun, mobilde soldan açılan çekmece */}
      <aside
        className={`nav-drawer flex flex-col pt-safe pb-safe ${mobileNavOpen ? 'is-open' : ''} ${navCollapsed ? 'is-collapsed' : ''}`}
        style={{ background: 'var(--bg-subtle)' }}
      >
        <div className={`flex items-center ${navCollapsed ? 'md:justify-center md:px-2' : 'justify-between px-4'} pt-4 pb-3`}>
          <button
            onClick={() => navigate('/panel')}
            title={t('app.appName')}
            className={`flex items-center gap-2.5 text-left ${navCollapsed ? 'md:justify-center' : ''}`}
            style={{ background: 'none', border: 'none', cursor: 'pointer' }}
          >
            <span className="logo-tile" style={{ width: 30, height: 30, fontSize: 12 }}>›_</span>
            <span
              className={`font-semibold text-[15px] tracking-tight ${navCollapsed ? 'md:hidden' : ''}`}
              style={{ color: 'var(--text)' }}
            >
              {t('app.appName')}
            </span>
          </button>

          {/* Masaüstü daralt/genişlet */}
          {!navCollapsed && (
            <button
              onClick={toggleNavCollapsed}
              title={t('nav.collapseNav', 'Menüyü daralt')}
              className="hidden md:grid place-items-center w-7 h-7 rounded-[6px] hover:bg-[var(--surface-2)] transition-colors"
              style={{ background: 'none', border: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
            >
              <PanelLeftClose size={15} />
            </button>
          )}

          <button
            onClick={() => setMobileNavOpen(false)}
            className="p-1.5 rounded-lg md:hidden"
            style={{ background: 'none', border: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
          >
            <X size={18} />
          </button>
        </div>

        {navCollapsed && (
          <div className="hidden md:flex justify-center pb-2">
            <button
              onClick={toggleNavCollapsed}
              title={t('nav.expandNav', 'Menüyü genişlet')}
              className="grid place-items-center w-9 h-8 rounded-[6px] hover:bg-[var(--surface-2)] transition-colors"
              style={{ background: 'none', border: '1px solid var(--border-2)', color: 'var(--text-3)', cursor: 'pointer' }}
            >
              <PanelLeftOpen size={15} />
            </button>
          </div>
        )}

        <nav className={`${navCollapsed ? 'md:px-2 px-3' : 'px-3'} flex flex-col gap-3 flex-1 overflow-y-auto py-1`}>
          {SECTION_META.map((sec) => {
            const sectionItems = visibleItems.filter((it) => it.section === sec.id)
            if (sectionItems.length === 0) return null
            return (
              <div key={sec.id} className="flex flex-col gap-0.5">
                <div
                  className={`pm-kicker px-2.5 pt-1 pb-1 ${navCollapsed ? 'md:hidden' : ''}`}
                >
                  {t(sec.labelKey, sec.fallback)}
                </div>
                {navCollapsed && sec.id !== 'workspace' && (
                  <div className="hidden md:block my-1 mx-2" style={{ borderTop: '1px solid var(--border-2)' }} />
                )}
                {sectionItems.map((it) => {
                  const isActive = active?.id === it.id
                  const Icon = it.icon
                  const label = t(it.labelKey, it.fallbackLabel)
                  return (
                    <button
                      key={it.id}
                      title={navCollapsed ? label : undefined}
                      onClick={() => {
                        navigate(it.path)
                        setMobileNavOpen(false)
                      }}
                      className={`nav-item-btn ${navCollapsed ? 'md:justify-center md:px-0' : ''}`}
                      style={{
                        background: isActive ? 'var(--accent-soft)' : 'transparent',
                        color: isActive ? 'var(--text)' : 'var(--text-2)',
                      }}
                    >
                      <span
                        className="absolute left-0 top-1/2 -translate-y-1/2 rounded-[2px] pointer-events-none"
                        style={{
                          width: 3,
                          height: 18,
                          background: 'var(--accent)',
                          opacity: isActive ? 1 : 0,
                        }}
                      />
                      <Icon
                        size={17}
                        className="shrink-0 pointer-events-none"
                        style={{ color: isActive ? 'var(--accent)' : 'inherit' }}
                      />
                      <span className={`flex-1 truncate pointer-events-none ${navCollapsed ? 'md:hidden' : ''}`}>
                        {label}
                      </span>
                    </button>
                  )
                })}
              </div>
            )
          })}
        </nav>

        {/* Hesap */}
        <div className={`${navCollapsed ? 'md:p-2 p-3' : 'p-3'} relative`} style={{ borderTop: '1px solid var(--border-2)' }}>
          {menuOpen && (
            <>
              <div className="fixed inset-0 z-40" onClick={() => setMenuOpen(false)} />
              <div
                className={`absolute bottom-full ${navCollapsed ? 'md:left-2 md:w-48 left-3 right-3' : 'left-3 right-3'} mb-2 py-1.5 z-50 pm-card`}
                style={{ boxShadow: 'var(--shadow-lg)' }}
              >
                <button
                  onClick={() => { setMenuOpen(false); navigate('/settings/persona') }}
                  className="w-full flex items-center gap-2.5 px-3 py-2 text-sm text-left hover:bg-[var(--surface-2)] transition-colors"
                  style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text)' }}
                >
                  <Settings size={15} /> {t('nav.settings', 'Ayarlar')}
                </button>
                <button
                  onClick={handleLogout}
                  className="w-full flex items-center gap-2.5 px-3 py-2 text-sm text-left hover:bg-[var(--surface-2)] transition-colors"
                  style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--error)' }}
                >
                  <LogOut size={15} /> {t('auth.logout')}
                </button>
              </div>
            </>
          )}
          <button
            onClick={() => setMenuOpen((v) => !v)}
            title={navCollapsed ? (username || '') : undefined}
            className={`w-full flex items-center ${navCollapsed ? 'md:justify-center md:p-1.5 p-2.5' : 'gap-2.5 p-2.5'} rounded-[var(--radius)] transition-colors hover:bg-[var(--surface-3)]`}
            style={{ border: '1px solid var(--border)', background: 'var(--surface-2)', cursor: 'pointer' }}
          >
            <div
              className="w-[32px] h-[32px] rounded-[6px] grid place-items-center font-bold text-xs shrink-0"
              style={{ background: 'var(--accent)', color: 'var(--accent-fg)', fontFamily: 'var(--font-mono)' }}
            >
              {username?.[0]?.toUpperCase()}
            </div>
            <div className={`flex-1 min-w-0 text-left ${navCollapsed ? 'md:hidden' : ''}`}>
              <div className="text-[13px] font-semibold truncate" style={{ color: 'var(--text)' }}>{username}</div>
              <div className="text-[10.5px]" style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }}>
                {role === 'admin' ? 'Admin' : t('chat.sidebar.member', 'Üye')}
              </div>
            </div>
          </button>
        </div>
      </aside>

      {/* MAIN */}
      <div
        className="flex flex-col min-w-0"
        style={{
          ['--chat-gap' as any]: `${chatGapPercent}%`,
        }}
      >
        {!isChatRoute && (
          <header
            className="flex items-center justify-between panel-content-container py-2.5 md:py-3.5 md:sticky md:top-0 z-[5]"
            style={{
              borderBottom: '1px solid var(--border)',
              background: 'color-mix(in srgb, var(--surface) 78%, transparent)',
              backdropFilter: 'blur(10px)',
            }}
          >
            <div className="min-w-0">
              <h1 className="text-[17px] md:text-[19px] font-bold m-0 truncate" style={{ color: 'var(--text)', letterSpacing: '-.02em' }}>
                {pageTitle}
              </h1>
              <div className="text-[12.5px] mt-0.5 hidden sm:block truncate" style={{ color: 'var(--text-3)' }}>
                {pageSubtitle}
              </div>
            </div>

            <div className="hidden md:flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => setCommandPaletteOpen(true)}
                className="pm-btn-ghost px-3 py-[7px] text-[12.5px]"
                style={{ background: 'var(--surface)' }}
              >
                <Search size={14} style={{ color: 'var(--text-3)' }} />
                <span>{t('nav.commandsShortcut', 'Komutlar')}</span>
                <kbd
                  className="text-[10.5px] px-1.5 py-0.5 rounded"
                  style={{
                    fontFamily: 'var(--font-mono)',
                    background: 'var(--surface-2)',
                    border: '1px solid var(--border)',
                    color: 'var(--text-3)',
                  }}
                >
                  ⌘K
                </kbd>
              </button>

              <button
                onClick={() => setShortcutsOpen(true)}
                title="Klavye kısayolları (Shift+?)"
                className="w-[36px] h-[36px] grid place-items-center rounded-[var(--radius)] transition-colors hover:bg-[var(--surface-2)]"
                style={{ border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text-2)', cursor: 'pointer' }}
              >
                <Keyboard size={16} />
              </button>

              <button
                onClick={() => navigate('/settings/persona')}
                title={t('nav.settings', 'Ayarlar')}
                className="w-[36px] h-[36px] grid place-items-center rounded-[var(--radius)] transition-colors hover:bg-[var(--surface-2)]"
                style={{ border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text-2)', cursor: 'pointer' }}
              >
                <Settings size={16} />
              </button>

              <button
                onClick={() => setTheme(isDark ? 'light' : 'dark')}
                title={isDark ? t('palette.lightMode') : t('palette.darkMode')}
                className="w-[36px] h-[36px] grid place-items-center rounded-[var(--radius)] transition-colors hover:bg-[var(--surface-2)]"
                style={{ border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text-2)', cursor: 'pointer' }}
              >
                {isDark ? <Sun size={16} /> : <Moon size={16} />}
              </button>
            </div>
          </header>
        )}

        <main className={isChatRoute ? 'flex-1 min-h-0' : 'flex-1 min-w-0 py-5 md:py-7 overflow-y-auto overflow-x-hidden panel-content-container'}>
          {isChatRoute ? (
            <Outlet />
          ) : (
            <div className="max-w-[1120px] mx-auto w-full min-w-0">
              <Outlet />
            </div>
          )}
        </main>
      </div>

      <CommandPalette />
      <ShortcutsModal />
    </div>
  )
}
