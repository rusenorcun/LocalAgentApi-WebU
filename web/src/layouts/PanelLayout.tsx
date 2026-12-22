import { Suspense, useEffect } from 'react'
import { Link, Outlet, useLocation } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Menu as MenuIcon } from 'lucide-react'
import { CONTENT_WIDTHS, useUIStore } from '../store/uiStore'
import { useSession } from '../hooks/useSession'
import { useIsDesktop } from '../hooks/useMediaQuery'
import { useGlobalShortcuts } from '../hooks/useGlobalShortcuts'
import { lockBodyScroll } from '../lib/scrollLock'
import { findPage, HOME_PATH } from '../app/navigation'
import { Empty, IconButton, Spinner } from '../components/ui/kit'
import CommandPalette from '../components/chat/CommandPalette'
import ShortcutsModal from '../components/ui/ShortcutsModal'
import AppSidebar from './AppSidebar'

/** Panel kabuğu: solda tek kenar çubuğu, sağda sayfa. Sayfa listesi: app/navigation.tsx */
export default function PanelLayout() {
  const { t } = useTranslation()
  const { pathname } = useLocation()
  const { can, ready } = useSession()
  const isDesktop = useIsDesktop()
  const navOpen = useUIStore((s) => s.mainNavOpen)
  const setNavOpen = useUIStore((s) => s.setMainNavOpen)
  const collapsed = useUIStore((s) => s.navCollapsed) && isDesktop
  const contentWidth = useUIStore((s) => s.contentWidth)
  useGlobalShortcuts(isDesktop)

  const page = findPage(pathname)
  const title = page ? t(`nav.${page.id}`) : ''

  useEffect(() => { setNavOpen(false) }, [pathname, isDesktop, setNavOpen])

  useEffect(() => {
    if (!page || page.fullBleed) return   // tam ekran sayfa başlığını kendisi yazar
    document.title = `${title} — LocalAgent`
    return () => { document.title = 'LocalAgent' }
  }, [page, title])

  // Çekmece açıkken: arka plan kaymasın + Esc ile kapansın.
  useEffect(() => {
    if (!navOpen) return
    const release = lockBodyScroll()
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setNavOpen(false) }
    window.addEventListener('keydown', onKey)
    return () => {
      release()
      window.removeEventListener('keydown', onKey)
    }
  }, [navOpen, setNavOpen])

  const allowed = can(page?.requires)
  const outlet = (
    <Suspense fallback={<Spinner />}>
      {allowed ? <Outlet /> : !ready ? <Spinner /> : (
        <Empty action={<Link to={HOME_PATH} className="pm-btn-ghost px-3 py-1.5 text-sm">{t('nav.chat')}</Link>}>
          {t('nav.noAccess')}
        </Empty>
      )}
    </Suspense>
  )

  return (
    <div
      className="flex h-[100dvh] overflow-hidden"
      style={{ background: 'var(--bg)', ['--content-w' as any]: `${CONTENT_WIDTHS[contentWidth]}px` }}
    >
      {navOpen && <div className="drawer-scrim md:hidden" onClick={() => setNavOpen(false)} />}
      <AppSidebar open={navOpen} collapsed={collapsed} />

      <div className="flex-1 min-w-0 flex flex-col">
        {page?.fullBleed ? outlet : (
          <>
            <div
              className="md:hidden flex items-center gap-2 px-2 h-12 shrink-0 pt-safe"
              style={{ borderBottom: '1px solid var(--border)', background: 'var(--surface)' }}
            >
              <IconButton icon={MenuIcon} label={t('nav.openMenu')} onClick={() => setNavOpen(true)} />
              <span className="font-semibold text-[15px] truncate" style={{ color: 'var(--text)' }}>{title}</span>
            </div>
            <main className="flex-1 min-h-0 overflow-y-auto overflow-x-hidden">
              <div className="content-column py-5 md:py-9">
                <header className="hidden md:block mb-6">
                  <h1 className="text-[22px] font-semibold m-0" style={{ color: 'var(--text)', letterSpacing: '-.02em' }}>{title}</h1>
                  {page && <p className="text-[13px] mt-1 mb-0" style={{ color: 'var(--text-3)' }}>{t(`navDesc.${page.id}`)}</p>}
                </header>
                {outlet}
              </div>
            </main>
          </>
        )}
      </div>

      <CommandPalette />
      <ShortcutsModal />
    </div>
  )
}
