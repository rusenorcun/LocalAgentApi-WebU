import { useEffect, useRef } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import {
  ArrowLeft, FileText, Keyboard, LogOut, Moon, PanelLeftClose, PanelLeftOpen, Search, Settings, SquarePen, Sun, X,
} from 'lucide-react'
import { HOME_PATH, isSettingsPath, PAGES, SETTINGS_GROUPS, SETTINGS_PATH, type Page } from '../app/navigation'
import { useSession } from '../hooks/useSession'
import { useTheme } from '../hooks/useTheme'
import { useAuthStore } from '../store/authStore'
import { useUIStore } from '../store/uiStore'
import { logout as apiLogout } from '../api/auth'
import { IconButton, Menu } from '../components/ui/kit'
import ChatHistory from '../components/chat/ChatHistory'

/**
 * Uygulamanın tek kenar çubuğu. Ortadaki bölüm sayfaya göre değişir:
 * ayarlarda ayar bölümleri, diğer her yerde sohbet geçmişi.
 * Mobilde aynı bileşen soldan açılan çekmecedir.
 */
export default function AppSidebar({ open, collapsed }: { open: boolean; collapsed: boolean }) {
  const { t } = useTranslation()
  const { pathname } = useLocation()
  const { can } = useSession()
  const toggleCollapsed = useUIStore((s) => s.toggleNavCollapsed)
  const setNavOpen = useUIStore((s) => s.setMainNavOpen)
  const openPalette = useUIStore((s) => s.setCommandPaletteOpen)

  const inSettings = isSettingsPath(pathname)
  // "Geri" ayarlara girilmeden önceki sayfaya döner.
  const lastMain = useRef(HOME_PATH)
  useEffect(() => { if (!inSettings) lastMain.current = pathname }, [inSettings, pathname])

  const visible = PAGES.filter((p) => can(p.requires))
  const links = (pages: Page[]) => pages.map((p) => (
    <NavItem key={p.id} to={p.path} icon={p.icon} label={t(`nav.${p.id}`)} collapsed={collapsed} />
  ))

  return (
    <aside
      className={`nav-drawer flex flex-col shrink-0 pt-safe pb-safe ${open ? 'is-open' : ''} ${collapsed ? 'is-collapsed' : ''}`}
      style={{ background: 'var(--bg-subtle)' }}
      aria-label={t('nav.menu')}
    >
      <div className={`flex items-center px-3 pt-3 pb-2 ${collapsed ? 'flex-col gap-2' : 'justify-between'}`}>
        <Link to={HOME_PATH} className="flex items-center gap-2.5 min-w-0" title={t('app.appName')}>
          <span className="logo-tile" style={{ width: 30, height: 30, fontSize: 12 }}>›_</span>
          {!collapsed && <span className="font-semibold text-[15px] truncate" style={{ color: 'var(--text)' }}>{t('app.appName')}</span>}
        </Link>
        <span className="hidden md:block">
          <IconButton
            icon={collapsed ? PanelLeftOpen : PanelLeftClose}
            label={`${t(collapsed ? 'nav.expand' : 'nav.collapse')} (Ctrl+B)`}
            onClick={toggleCollapsed}
            size={16}
          />
        </span>
        <span className="md:hidden">
          <IconButton icon={X} label={t('common.close')} onClick={() => setNavOpen(false)} />
        </span>
      </div>

      <nav className="px-2 flex flex-col gap-0.5" aria-label={t('nav.menu')}>
        {inSettings ? (
          <NavItem to={lastMain.current} icon={ArrowLeft} label={t('nav.back')} collapsed={collapsed} plain />
        ) : (
          <>
            <NavItem to={HOME_PATH} icon={SquarePen} label={t('chat.newChat')} collapsed={collapsed} plain hint="Alt+N" />
            <NavItem icon={Search} label={t('common.search')} collapsed={collapsed} hint="Ctrl+K" onClick={() => openPalette(true)} />
            {links(visible.filter((p) => p.group === 'main'))}
          </>
        )}
      </nav>

      <div className="flex-1 min-h-0 overflow-y-auto px-2 pt-3 pb-2">
        {inSettings ? (
          <nav aria-label={t('nav.settings')}>
            {SETTINGS_GROUPS.map((group) => {
              const pages = visible.filter((p) => p.group === group)
              return pages.length > 0 && (
                <div key={group} className="flex flex-col gap-0.5 mb-4">
                  {!collapsed && <div className="side-label">{t(`navGroup.${group}`)}</div>}
                  {links(pages)}
                </div>
              )
            })}
          </nav>
        ) : !collapsed && <ChatHistory />}
      </div>

      <AccountMenu collapsed={collapsed} />
    </aside>
  )
}

function NavItem({ to, icon: Icon, label, collapsed, hint, onClick, plain = false }: {
  to?: string; icon: Page['icon']; label: string; collapsed: boolean; hint?: string; onClick?: () => void
  /** Etkin sayfa olarak işaretlenmez (eylem bağlantısı). */
  plain?: boolean
}) {
  const setNavOpen = useUIStore((s) => s.setMainNavOpen)
  const body = (
    <>
      <Icon size={17} className="shrink-0" />
      {!collapsed && <span className="flex-1 truncate">{label}</span>}
      {!collapsed && hint && <kbd className="side-hint">{hint}</kbd>}
    </>
  )
  const cls = `nav-item ${collapsed ? 'justify-center' : ''}`
  const title = collapsed ? label : undefined
  if (!to) return <button type="button" className={cls} title={title} aria-label={label} onClick={onClick}>{body}</button>
  if (plain) return <Link to={to} className={cls} title={title} aria-label={label} onClick={() => setNavOpen(false)}>{body}</Link>
  return (
    <NavLink to={to} className={({ isActive }) => `${cls} ${isActive ? 'is-active' : ''}`} title={title} aria-label={label} onClick={() => setNavOpen(false)}>
      {body}
    </NavLink>
  )
}

function AccountMenu({ collapsed }: { collapsed: boolean }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { username, can } = useSession()
  const { isDark, toggleTheme } = useTheme()
  const setShortcutsOpen = useUIStore((s) => s.setShortcutsOpen)
  const clearSession = useAuthStore((s) => s.logout)

  const logout = async () => {
    await apiLogout().catch(() => {})
    clearSession()
    navigate('/login')
  }

  return (
    <div className="p-2" style={{ borderTop: '1px solid var(--border)' }}>
      <Menu
        label={t('nav.accountMenu')}
        items={[
          { label: t('nav.settings'), icon: Settings, onSelect: () => navigate(SETTINGS_PATH) },
          { label: t(isDark ? 'palette.lightMode' : 'palette.darkMode'), icon: isDark ? Sun : Moon, onSelect: toggleTheme },
          { label: t('nav.shortcuts'), icon: Keyboard, onSelect: () => setShortcutsOpen(true) },
          { label: t('nav.docs'), icon: FileText, onSelect: () => navigate('/docs') },
          'divider',
          { label: t('auth.logout'), icon: LogOut, onSelect: logout, danger: true },
        ]}
        trigger={({ open, toggle, ref }) => (
          <button
            ref={ref}
            type="button"
            onClick={toggle}
            aria-haspopup="menu"
            aria-expanded={open}
            aria-label={t('nav.accountMenu')}
            className={`nav-item ${collapsed ? 'justify-center' : ''}`}
          >
            <span
              className="w-7 h-7 rounded-full grid place-items-center font-semibold text-xs shrink-0"
              style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
            >
              {username?.[0]?.toUpperCase()}
            </span>
            {!collapsed && (
              <>
                <span className="flex-1 min-w-0 truncate" style={{ color: 'var(--text)' }}>{username}</span>
                {can('admin') && <span className="text-[11px] font-normal" style={{ color: 'var(--text-3)' }}>{t('nav.admin')}</span>}
                <Settings size={15} className="shrink-0" />
              </>
            )}
          </button>
        )}
      />
    </div>
  )
}
