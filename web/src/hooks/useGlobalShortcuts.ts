import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useUIStore } from '../store/uiStore'
import { HOME_PATH } from '../app/navigation'
import { useTheme } from './useTheme'

/** Panelin her yerinde çalışan kısayollar. Liste: components/ui/ShortcutsModal.tsx */
export function useGlobalShortcuts(isDesktop: boolean) {
  const navigate = useNavigate()
  const { toggleTheme } = useTheme()

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const ui = useUIStore.getState()
      const mod = e.ctrlKey || e.metaKey
      const key = e.key.toLowerCase()
      if (e.altKey && !mod && key === 'n') {
        e.preventDefault()
        navigate(HOME_PATH)
      } else if (mod && !e.shiftKey && !e.altKey && key === 'b') {
        e.preventDefault()
        if (isDesktop) ui.toggleNavCollapsed()
        else ui.setMainNavOpen(!ui.mainNavOpen)
      } else if (mod && e.shiftKey && key === 'l') {
        e.preventDefault()
        toggleTheme()
      } else if (e.key === '?' && !mod && !e.altKey) {
        const el = document.activeElement as HTMLElement | null
        if (el?.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el?.tagName ?? '')) return
        e.preventDefault()
        ui.setShortcutsOpen(!ui.shortcutsOpen)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isDesktop, navigate, toggleTheme])
}
